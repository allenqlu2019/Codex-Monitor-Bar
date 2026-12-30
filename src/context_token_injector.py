#!/usr/bin/env python3
"""Inject Codex context/token stats into the existing Codex Desktop window.

This helper talks to a Codex Desktop renderer through Chrome DevTools Protocol.
It does not modify Codex.app, app.asar, app state, or local session JSONL files.
Codex must be launched with a local --remote-debugging-port first.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import socket
import stat
import struct
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import context_token_inspector as inspector
import composer_metrics


DEFAULT_PORT = 9222
MAX_CDP_BYTES = 8 * 1024 * 1024
ASSISTANT_DETAIL_ITEM_LIMIT = 40
DETAIL_SESSION_LIMIT = 6
DETAIL_CACHE_LIMIT = 24
_DETAIL_CACHE: dict[str, tuple[os.stat_result, int, dict[str, Any]]] = {}


class CDPError(RuntimeError):
    pass


def _windows_devtools_rows(port: int, connected: bool):
    """Read only matching IPv4 endpoint records, without a subprocess or disk cache."""
    import ctypes

    # GetExtendedTcpTable with TCP_TABLE_OWNER_PID_LISTENER (3) or OWNER_PID_ALL (5).
    # MIB_TCPROW_OWNER_PID has six DWORDs. Addresses and ports are network-order.
    get_table = ctypes.WinDLL("iphlpapi.dll", winmode=0x800).GetExtendedTcpTable  # System32 only
    dword = ctypes.c_uint32
    get_table.argtypes = [ctypes.c_void_p, ctypes.POINTER(dword), ctypes.c_int, dword, ctypes.c_int, dword]
    get_table.restype = dword
    size = dword(16384)
    for _ in range(4):
        buffer = ctypes.create_string_buffer(size.value)
        result = get_table(buffer, ctypes.byref(size), False, socket.AF_INET, 5 if connected else 3, 0)
        if result != 122:  # ERROR_INSUFFICIENT_BUFFER; the table may grow between calls.
            break
    if result:
        raise ctypes.WinError(result)
    row = struct.Struct("<I4sI4sII")
    count, = struct.unpack_from("<I", buffer)
    if count > (len(buffer) - 4) // row.size:
        raise CDPError("Invalid Windows TCP owner table")
    for i in range(count):
        state, local, local_port, remote, remote_port, pid = row.unpack_from(buffer, 4 + i * row.size)
        if socket.ntohs(local_port & 0xffff) == port:
            yield state, local, remote, socket.ntohs(remote_port & 0xffff), pid


def check_devtools_owner(port: int, owner_pid: int | None, sock: socket.socket | None = None) -> None:
    """Verify the launcher-approved listener and, after connect, the exact server-side socket."""
    if owner_pid is None or os.name != "nt":
        return
    loopback = socket.inet_aton("127.0.0.1")
    peer_port = sock.getsockname()[1] if sock is not None else None
    listener = False
    connected = False
    try:
        for state, local, remote, remote_port, pid in _windows_devtools_rows(port, sock is not None):
            if state == 2:  # MIB_TCP_STATE_LISTEN
                if local != loopback or pid != owner_pid:
                    raise CDPError("Unexpected DevTools listener address or process")
                listener = True
            elif state == 5 and local == remote == loopback and remote_port == peer_port:
                # Checking the listener alone misses replacement between the lookup and connect().
                if pid != owner_pid:
                    raise CDPError("Unexpected DevTools connection owner")
                connected = True
    except (ImportError, AttributeError, OSError) as exc:
        raise CDPError("Cannot verify Windows DevTools owner") from exc
    if not listener or (sock is not None and not connected):
        raise CDPError("No verified DevTools endpoint")


class CDPClient:
    def __init__(self, websocket_url: str, timeout: float = 5.0, *, owner_pid: int | None = None) -> None:
        self.websocket_url = websocket_url
        self.timeout = timeout
        self.sock = self._connect(websocket_url, owner_pid)
        self.next_id = 1

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        message_id = self.next_id
        self.next_id += 1
        self._send_json({"id": message_id, "method": method, "params": params or {}})
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            message = self._recv_json()
            if message.get("id") != message_id:
                continue
            if "error" in message:
                raise CDPError(str(message["error"]))
            result = message.get("result")
            if not isinstance(result, dict):
                raise CDPError("Malformed DevTools response")
            return result
        raise TimeoutError(f"Timed out waiting for CDP response to {method}")

    def evaluate(self, expression: str) -> Any:
        result = self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": True,
                "returnByValue": True,
                "userGesture": False,
            },
        )
        if "exceptionDetails" in result:
            raise CDPError(str(result["exceptionDetails"]))
        remote = result.get("result")
        if not isinstance(remote, dict):
            raise CDPError("Malformed evaluation result")
        return remote.get("value")

    def _connect(self, websocket_url: str, owner_pid: int | None) -> socket.socket:
        parsed = urllib.parse.urlparse(websocket_url)
        port = parsed.port
        if not port or not local_debugger_url(websocket_url, port):
            raise ValueError("Expected a local DevTools page WebSocket")
        check_devtools_owner(port, owner_pid)
        sock = socket.create_connection(("127.0.0.1", port), timeout=self.timeout)
        try:
            check_devtools_owner(port, owner_pid, sock)
            self._upgrade(sock, parsed, port)
        except Exception:
            sock.close()
            raise
        return sock

    def _upgrade(self, sock: socket.socket, parsed, port: int) -> None:
        sock.settimeout(self.timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {parsed.path} HTTP/1.1\r\n"
            f"Host: {parsed.hostname}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        sock.sendall(request.encode("ascii"))
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = sock.recv(4096)
            if not chunk or len(response) + len(chunk) > 16384:
                raise CDPError("Invalid WebSocket handshake")
            response += chunk
        headers = response.split(b"\r\n\r\n", 1)[0].split(b"\r\n")
        expected = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
        ).digest())
        if b" 101 " not in headers[0] or not any(
            h.lower().startswith(b"sec-websocket-accept:") and h.partition(b":")[2].strip() == expected
            for h in headers[1:]
        ):
            raise CDPError("WebSocket handshake failed")

    def _send_json(self, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.sock.sendall(masked_websocket_frame(data))

    def _recv_json(self) -> dict[str, Any]:
        while True:
            opcode, payload = read_websocket_frame(self.sock)
            if opcode == 1:
                try:
                    data = json.loads(payload.decode("utf-8"))
                except (ValueError, RecursionError) as exc:
                    raise CDPError("Invalid DevTools message") from exc
                if isinstance(data, dict):
                    return data
                raise CDPError("Unexpected DevTools message")
            if opcode == 9:
                # Chromium may ping long-lived CDP clients. A masked pong keeps
                # the connection alive across normal ten-second refresh gaps.
                self.sock.sendall(masked_websocket_frame(payload, opcode=10))
            if opcode == 8:
                raise CDPError("WebSocket closed by target")


def masked_websocket_frame(payload: bytes, opcode: int = 1) -> bytes:
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    mask = secrets.token_bytes(4)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return bytes(header) + mask + masked


def read_websocket_frame(sock: socket.socket) -> tuple[int, bytes]:
    first = read_exact(sock, 2)
    opcode = first[0] & 0x0F
    masked = bool(first[1] & 0x80)
    length = first[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", read_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", read_exact(sock, 8))[0]
    if length > MAX_CDP_BYTES:
        raise CDPError("DevTools message too large")
    mask = read_exact(sock, 4) if masked else b""
    payload = read_exact(sock, length)
    if masked:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


def read_exact(sock: socket.socket, length: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < length:
        chunk = sock.recv(length - len(chunks))
        if not chunk:
            raise CDPError("Unexpected WebSocket EOF")
        chunks.extend(chunk)
    return bytes(chunks)


def devtools_targets(port: int, owner_pid: int | None = None) -> list[dict[str, Any]]:
    # A direct connection neither uses system proxies nor follows redirects.
    check_devtools_owner(port, owner_pid)
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        if owner_pid is not None and os.name == "nt":
            connection.connect()
            check_devtools_owner(port, owner_pid, connection.sock)
        connection.request("GET", "/json")
        response = connection.getresponse()
        if response.status != 200:
            raise CDPError("Unexpected DevTools response")
        raw = response.read(MAX_CDP_BYTES + 1)
        if len(raw) > MAX_CDP_BYTES:
            raise CDPError("DevTools target list too large")
        data = json.loads(raw)
    except (http.client.HTTPException, OSError, ValueError, RecursionError) as exc:
        raise CDPError(
            f"Cannot connect to the Codex renderer on 127.0.0.1:{port}. "
            "Launch ChatGPT or Codex with --remote-debugging-port first."
        ) from exc
    finally:
        connection.close()
    return [item for item in data if isinstance(item, dict) and
            local_debugger_url(item.get("webSocketDebuggerUrl"), port)] if isinstance(data, list) else []


def local_debugger_url(value: Any, port: int) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(
        rf"(?i:ws://(?:127\.0\.0\.1|localhost)):{port}/devtools/page/[a-zA-Z0-9_-]{{1,128}}",
        value, re.ASCII,
    ))


def select_target(targets: list[dict[str, Any]]) -> dict[str, Any]:
    pages = [
        target
        for target in targets
        if target.get("type") == "page"
        and is_codex_renderer_target(target)
        and target_score(target) > 0
    ]
    candidates = sorted(pages, key=target_score, reverse=True)
    for target in candidates:
        if target.get("webSocketDebuggerUrl"):
            return target
    raise CDPError("No debuggable Codex renderer target found")


def is_codex_renderer_target(target: dict[str, Any]) -> bool:
    url = str(target.get("url") or "").lower().split("?", 1)[0].split("#", 1)[0]
    return url in {"app://-/index.html", "app://codex/", "app://codex/index.html"}


def target_score(target: dict[str, Any]) -> int:
    title = str(target.get("title") or "").lower()
    url = str(target.get("url") or "").lower()
    decoded_url = urllib.parse.unquote(url)
    score = 0
    if url.startswith("app://"):
        score += 100
    # ChatGPT.app exposes utility pages (for example the avatar overlay) on the
    # same CDP endpoint as the main Codex window. Always prefer the un-routed
    # index page so the monitor is not injected into an invisible utility view.
    if url in {"app://-/index.html", "app://codex/index.html"}:
        score += 200
    if "initialroute=" in decoded_url:
        score -= 100
    if "avatar-overlay" in decoded_url:
        score -= 300
    if "codex" in title or "codex" in url:
        score += 40
    if "chatgpt" in title:
        score += 30
    return score


def runtime_state(client: CDPClient) -> dict[str, Any]:
    expression = r"""
(() => {
  function attr(el, name) { return el && el.getAttribute ? el.getAttribute(name) : null; }
  function activeSidebarRow() {
    return document.querySelector('[data-app-action-sidebar-thread-row][data-app-action-sidebar-thread-active="true"]') ||
      document.querySelector('[data-app-action-sidebar-thread-row][aria-current="page"]') ||
      document.querySelector('[data-app-action-sidebar-thread-active="true"]') ||
      document.querySelector('[data-app-action-sidebar-thread-row][data-app-action-sidebar-thread-active]:not([data-app-action-sidebar-thread-active="false"])');
  }
  const activeRow =
    activeSidebarRow();
  const activeId =
    attr(activeRow, 'data-app-action-sidebar-thread-id') ||
    attr(activeRow && activeRow.querySelector('[data-app-action-sidebar-thread-id]'), 'data-app-action-sidebar-thread-id') ||
    attr(document.querySelector('[data-conversation-id]'), 'data-conversation-id') ||
    attr(document.querySelector('[data-above-composer-conversation-id]'), 'data-above-composer-conversation-id') ||
    null;
  return { activeThreadId: activeId };
})()
"""
    value = client.evaluate(expression)
    return value if isinstance(value, dict) else {}


def build_payload(
    paths: list[str],
    limit: int,
    selected_thread_id: str | None,
    detail_limit: int = DETAIL_SESSION_LIMIT,
) -> dict[str, Any]:
    files = inspector.session_files(paths, limit=limit)
    summaries = [inspector.summarize_session_fast(path) for path in files]
    summaries = [summary for summary in summaries if summary.get("session_total_tokens")]
    by_thread: dict[str, dict[str, Any]] = {}
    for summary in summaries:
        thread_id = summary.get("thread_id")
        if not thread_id:
            continue
        normalized = normalize_thread_id(str(thread_id))
        by_thread[normalized] = summary
        by_thread[f"local:{normalized}"] = summary
    selected = summaries[0] if summaries else None
    active_selected = by_thread.get(normalize_thread_id(selected_thread_id or "")) if selected_thread_id else None
    if selected_thread_id and active_selected is None:
        active_path = session_file_for_thread(paths, selected_thread_id)
        known_paths = {str(summary.get("path")) for summary in summaries}
        if active_path and str(active_path) not in known_paths:
            summary = inspector.summarize_session_fast(active_path)
            normalized = normalize_thread_id(str(summary.get("thread_id") or ""))
            if normalized == normalize_thread_id(selected_thread_id) and summary.get("session_total_tokens"):
                summaries.append(summary)
                by_thread[normalized] = summary
                by_thread[f"local:{normalized}"] = summary
                active_selected = summary

    compact_summaries = []
    for summary in summaries:
        compact_summaries.append(
            {
                "thread_id": summary.get("thread_id"),
                "thread_keys": thread_keys(summary.get("thread_id")),
                "cwd": summary.get("cwd"),
                "updated_at": summary.get("updated_at"),
                "latest_context_tokens": summary.get("latest_context_tokens"),
                "context_window": summary.get("context_window"),
                "latest_context_percent": summary.get("latest_context_percent"),
                "latest_turn_total_tokens": summary.get("latest_turn_total_tokens"),
                "latest_turn_input_tokens": summary.get("latest_turn_input_tokens"),
                "latest_turn_cached_input_tokens": summary.get("latest_turn_cached_input_tokens"),
                "latest_turn_output_tokens": summary.get("latest_turn_output_tokens"),
                "latest_turn_reasoning_tokens": summary.get("latest_turn_reasoning_tokens"),
                "session_total_tokens": summary.get("session_total_tokens"),
                "session_input_tokens": summary.get("session_input_tokens"),
                "session_cached_input_tokens": summary.get("session_cached_input_tokens"),
                "session_output_tokens": summary.get("session_output_tokens"),
                "session_reasoning_tokens": summary.get("session_reasoning_tokens"),
                "hover": inspector.format_hover(summary),
                "footer": inspector.format_reply_footer(summary),
                "badge": compact_badge(summary),
            }
        )

    details_by_thread: dict[str, dict[str, Any]] = {}
    detail: dict[str, Any] | None = None
    detail_summaries = summaries[: max(0, detail_limit)]
    if active_selected and active_selected not in detail_summaries:
        detail_summaries.append(active_selected)
    for summary in detail_summaries:
        if not summary.get("path"):
            continue
        parsed = cached_session_detail(str(summary["path"]), summary)
        assistant_token_messages = [
            message
            for message in parsed.get("messages", [])
            if message.get("role") == "assistant" and message.get("token_usage")
        ]
        total_rounds = len(assistant_token_messages)
        assistant_item_messages = assistant_token_messages[-ASSISTANT_DETAIL_ITEM_LIMIT:]
        assistant_start_index = total_rounds - len(assistant_item_messages)
        assistant_items = [
            {
                "footer": message.get("token_footer"),
                "chip": inspector.format_reply_chip(
                    message["token_usage"],
                    user_turn_index=message.get("turn_index"),
                    user_total_turns=message.get("total_turns"),
                    assistant_turn_index=assistant_start_index + index,
                    assistant_total_turns=total_rounds,
                ),
                "tokenUsage": message["token_usage"],
                "textPrefix": text_prefix(message.get("text")),
                "roundIndex": message.get("turn_index") or index,
                "totalRounds": message.get("total_turns") or total_rounds,
                "userTurnIndex": message.get("turn_index"),
                "userTotalTurns": message.get("total_turns"),
                "assistantTurnIndex": assistant_start_index + index,
                "assistantTotalTurns": total_rounds,
            }
            for index, message in enumerate(assistant_item_messages, start=1)
        ]
        assistant_chips = [
            item["chip"]
            for item in assistant_items
        ]
        assistant_footers = [
            item["footer"]
            for item in assistant_items
            if item.get("footer")
        ]
        item_detail = {
            "thread_id": summary.get("thread_id"),
            "updated_at": summary.get("updated_at"),
            "footer": inspector.format_reply_footer(summary),
            "assistantFooters": assistant_footers,
            "assistantChips": assistant_chips,
            "assistantItems": assistant_items,
        }
        for key in thread_keys(summary.get("thread_id")):
            details_by_thread[key] = item_detail
        if selected and selected.get("thread_id") == summary.get("thread_id"):
            detail = item_detail

    return {
        "activeThreadId": selected_thread_id,
        "selectedThreadId": (selected or {}).get("thread_id") or selected_thread_id,
        "summaries": compact_summaries,
        "detail": detail,
        "detailsByThread": details_by_thread,
        "updatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def cached_session_detail(path: str, summary: dict[str, Any]) -> dict[str, Any]:
    with Path(path).open("rb") as handle:
        info = os.fstat(handle.fileno())
        cached = _DETAIL_CACHE.get(path)
        parsed = {}
        if cached and os.path.samestat(cached[0], info):
            previous, offset, detail = cached
            if previous.st_size == info.st_size and previous.st_mtime_ns == info.st_mtime_ns:
                return detail
            if info.st_size > previous.st_size:
                # Do not keep partially applied rows in the cache after a read error.
                del _DETAIL_CACHE[path]
                parsed = detail
                handle.seek(offset)
        rows = inspector.complete_jsonl_rows(handle, info.st_size)
        inspector.extend_session_detail(parsed, rows, summary=summary)
        next_offset = handle.tell()
    if path not in _DETAIL_CACHE and len(_DETAIL_CACHE) >= DETAIL_CACHE_LIMIT:
        _DETAIL_CACHE.pop(next(iter(_DETAIL_CACHE)))
    _DETAIL_CACHE[path] = (info, next_offset, parsed)
    return parsed


def compact_badge(summary: dict[str, Any]) -> str:
    percent = summary.get("latest_context_percent")
    if isinstance(percent, float):
        return f"{percent:.1f}% ctx"
    total = summary.get("session_total_tokens")
    if isinstance(total, int):
        return f"{total // 1000}k tok"
    return "tokens"


def text_prefix(value: Any, limit: int = 120) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def normalize_thread_id(thread_id: str) -> str:
    if thread_id.startswith("local:"):
        return thread_id.removeprefix("local:")
    return thread_id


def thread_keys(thread_id: Any) -> list[str]:
    if not thread_id:
        return []
    normalized = normalize_thread_id(str(thread_id))
    return [normalized, f"local:{normalized}"]


def session_file_for_thread(paths: list[str], thread_id: str | None) -> Path | None:
    normalized = normalize_thread_id(thread_id or "")
    if not normalized:
        return None
    for path in inspector.session_files(paths, limit=None):
        if normalized in path.stem:
            return path
    return None


INJECTION_SCRIPT = r"""
(payload => {
  // Bump this only when closures or event handlers change. A long-lived
  // renderer may still contain an observer from an older plugin release.
  const RUNTIME_VERSION = 6;
  const ROOT_ID = 'codex-context-token-inspector-root';
  const STYLE_ID = 'codex-context-token-inspector-style';
  const FOOTER_ATTR = 'data-context-token-footer';
  const CHIP_ATTR = 'data-context-token-chip';
  const BADGE_ATTR = 'data-context-token-badge';
  const SIDEBAR_HOVER_ATTR = 'data-context-token-sidebar-hover';
  const COLLAPSE_KEY = 'codex-context-token-inspector-collapsed';
  const POSITION_KEY = 'codex-context-token-inspector-position';
  const UNIT_KEY = 'codex-context-token-inspector-unit';
  const UNIT_DEFAULTED_KEY = 'codex-context-token-inspector-unit-defaulted';
  const previousRuntimeVersion = window.__codexContextTokenInspectorRuntimeVersion;
  const runtimeChanged = previousRuntimeVersion !== RUNTIME_VERSION;
  window.__codexContextTokenInspectorRuntimeVersion = RUNTIME_VERSION;

  const I18N = {
    en: {
      monitor: 'Monitor', tokenUnit: 'Token unit', rawUnit: 'raw',
      expandMonitor: 'Expand Monitor', collapseMonitor: 'Collapse Monitor',
      status: 'status', left: 'left', context: 'context', turn: 'turn', session: 'session',
      inputShort: 'in', cachedShort: 'cached', outputShort: 'out', reasoningShort: 'reason',
      sessionTotal: 'Session total', input: 'Input', cachedInput: 'Cached input',
      output: 'Output', reasoning: 'Reasoning', token: 'Token', current: 'Current',
      total: 'Total', rounds: 'Rounds', user: 'User', assistant: 'Assistant',
      contextTitle: 'Context', turnTitle: 'Turn', sessionTitle: 'Session', tokens: 'tokens',
      userRounds: 'User rounds', assistantRounds: 'Assistant rounds',
      noRecords: 'No token records found.', madeBy: 'Made by Kevin KE',
      unknown: 'UNKNOWN', high: 'HIGH', watch: 'WATCH', ok: 'OK',
    },
    zh: {
      monitor: '监控', tokenUnit: 'Token 单位', rawUnit: '原值',
      expandMonitor: '展开监控', collapseMonitor: '收起监控',
      status: '状态', left: '剩余', context: '上下文', turn: '本轮', session: '会话',
      inputShort: '输入', cachedShort: '缓存', outputShort: '输出', reasoningShort: '推理',
      sessionTotal: '会话总计', input: '输入', cachedInput: '缓存输入',
      output: '输出', reasoning: '推理', token: 'Token', current: '当前',
      total: '总计', rounds: '轮次', user: '用户', assistant: '助手',
      contextTitle: '上下文', turnTitle: '本轮', sessionTitle: '会话', tokens: 'Token',
      userRounds: '用户轮次', assistantRounds: '助手轮次',
      noRecords: '暂无 Token 记录。', madeBy: 'Kevin KE 制作',
      unknown: '未知', high: '高', watch: '注意', ok: '正常',
    },
  };

  function uiLanguage() {
    const language = String(document.documentElement.lang || navigator.language || 'en').toLowerCase();
    return language.startsWith('zh') ? 'zh' : 'en';
  }
  function tr(key) {
    const language = uiLanguage();
    return I18N[language][key] || I18N.en[key] || key;
  }
  function labeled(key, value) {
    return uiLanguage() === 'zh' ? `${tr(key)}：${value}` : `${tr(key)}: ${value}`;
  }
  function parenthesized(value) {
    return uiLanguage() === 'zh' ? `（${value}）` : `(${value})`;
  }
  function joined(values) {
    return values.join(uiLanguage() === 'zh' ? '，' : ', ');
  }

  function n(value) {
    return value == null ? '-' : new Intl.NumberFormat().format(value);
  }
  function ensureDefaultUnit() {
    if (!localStorage.getItem(UNIT_DEFAULTED_KEY)) {
      localStorage.setItem(UNIT_KEY, 'k');
      localStorage.setItem(UNIT_DEFAULTED_KEY, 'true');
    }
  }
  function unitMode() {
    const value = localStorage.getItem(UNIT_KEY);
    return ['raw', 'k', 'm'].includes(value) ? value : 'k';
  }
  function token(value) {
    if (value == null || Number.isNaN(Number(value))) return '-';
    const number = Number(value);
    const mode = unitMode();
    if (mode === 'k') {
      const scaled = number / 1000;
      const digits = Math.abs(scaled) >= 1000 ? 0 : Math.abs(scaled) >= 100 ? 1 : 2;
      return `${new Intl.NumberFormat(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(scaled)}K`;
    }
    if (mode === 'm') return `${(number / 1000000).toFixed(Math.abs(number) >= 10000000 ? 1 : 2)}M`;
    return n(number);
  }
  function pct(value) {
    return typeof value === 'number' ? `${value.toFixed(1)}%` : '-';
  }
  function pressure(value) {
    if (typeof value !== 'number') return tr('unknown');
    if (value >= 85) return tr('high');
    if (value >= 70) return tr('watch');
    return tr('ok');
  }
  function remainingContext(item) {
    if (typeof item?.latest_context_tokens !== 'number' || typeof item?.context_window !== 'number') return null;
    return Math.max(item.context_window - item.latest_context_tokens, 0);
  }
  function summaryHover(item) {
    return [
      labeled('sessionTotal', token(item.session_total_tokens)),
      labeled('input', token(item.session_input_tokens)),
      labeled('cachedInput', token(item.session_cached_input_tokens)),
      labeled('output', token(item.session_output_tokens)),
      labeled('reasoning', token(item.session_reasoning_tokens)),
    ].join('\n');
  }
  function itemChip(item, roundIndex, totalRounds) {
    const usage = item?.tokenUsage || {};
    const userIndex = item.userTurnIndex;
    const userTotal = item.userTotalTurns;
    const assistantIndex = item.assistantTurnIndex || item.roundIndex || roundIndex;
    const assistantTotal = item.assistantTotalTurns || item.totalRounds || totalRounds;
    const roundValues = userIndex && userTotal
      ? `${tr('user')} ${userIndex}/${userTotal}  | ${tr('assistant')} ${assistantIndex}/${assistantTotal}`
      : `${tr('assistant')} ${assistantIndex}/${assistantTotal}`;
    const current = `${tr('current')} ${token(usage.latest_context_tokens)}/${token(usage.context_window)} ${parenthesized(pct(usage.latest_context_percent))}`;
    return `${labeled('token', current)} | ${tr('total')} ${token(usage.latest_turn_total_tokens)}/${token(usage.session_total_tokens)}   ` +
      labeled('rounds', roundValues);
  }
  function itemTitle(item, roundIndex, totalRounds) {
    const usage = item?.tokenUsage || {};
    const userIndex = item.userTurnIndex;
    const userTotal = item.userTotalTurns;
    const assistantIndex = item.assistantTurnIndex || item.roundIndex || roundIndex;
    const assistantTotal = item.assistantTotalTurns || item.totalRounds || totalRounds;
    const turnBreakdown = joined([
      `${tr('inputShort')} ${token(usage.latest_turn_input_tokens)}`,
      `${tr('outputShort')} ${token(usage.latest_turn_output_tokens)}`,
      `${tr('reasoningShort')} ${token(usage.latest_turn_reasoning_tokens)}`,
    ]);
    const lines = [
      labeled('contextTitle', `${token(usage.latest_context_tokens)} / ${token(usage.context_window)} ${parenthesized(pct(usage.latest_context_percent))}`),
      labeled('turnTitle', `${token(usage.latest_turn_total_tokens)} ${tr('tokens')} ${parenthesized(turnBreakdown)}`),
      labeled('sessionTitle', `${token(usage.session_total_tokens)} ${tr('tokens')}`),
    ];
    if (userIndex && userTotal) lines.push(labeled('userRounds', `${userIndex}/${userTotal}`));
    lines.push(labeled('assistantRounds', `${assistantIndex}/${assistantTotal}`));
    return lines.join('\n');
  }
  function rowThreadId(row) {
    return row.getAttribute('data-app-action-sidebar-thread-id') ||
      row.querySelector('[data-app-action-sidebar-thread-id]')?.getAttribute('data-app-action-sidebar-thread-id') ||
      null;
  }
  function normalizeThreadId(threadId) {
    return String(threadId || '').replace(/^local:/, '');
  }
  function threadKeys(threadId) {
    const normalized = normalizeThreadId(threadId);
    return [String(threadId || ''), normalized, `local:${normalized}`].filter(Boolean);
  }
  function activeSidebarRow() {
    return document.querySelector('[data-app-action-sidebar-thread-row][data-app-action-sidebar-thread-active="true"]') ||
      document.querySelector('[data-app-action-sidebar-thread-row][aria-current="page"]') ||
      document.querySelector('[data-app-action-sidebar-thread-active="true"]') ||
      document.querySelector('[data-app-action-sidebar-thread-row][data-app-action-sidebar-thread-active]:not([data-app-action-sidebar-thread-active="false"])');
  }
  function activeThreadId() {
    const row = activeSidebarRow();
    return row ? rowThreadId(row) : null;
  }
  function ensureStyle() {
    let style = document.getElementById(STYLE_ID);
    if (!style) {
      style = document.createElement('style');
      style.id = STYLE_ID;
      document.head.appendChild(style);
    }
    const css = `
      [${BADGE_ATTR}] {
        display: inline-flex;
        align-items: center;
        width: fit-content;
        max-width: 100%;
        margin-top: 4px;
        padding: 2px 6px;
        border-radius: 6px;
        background: color-mix(in srgb, CanvasText 9%, transparent);
        color: color-mix(in srgb, CanvasText 72%, transparent);
        font: 11px/1.2 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        pointer-events: none;
      }
      .cti-hud {
        position: fixed;
        right: 14px;
        bottom: 16px;
        z-index: 2147483647;
        width: max-content;
        min-width: 180px;
        max-width: min(760px, calc(100vw - 28px));
        border: 1px solid color-mix(in srgb, CanvasText 16%, transparent);
        border-radius: 8px;
        background: color-mix(in srgb, Canvas 94%, transparent);
        color: CanvasText;
        box-shadow: 0 12px 36px color-mix(in srgb, CanvasText 18%, transparent);
        backdrop-filter: blur(16px);
        font: 12px/1.35 ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
        overflow: hidden;
        user-select: none;
      }
      .cti-hud button {
        display: inline-grid;
        place-items: center;
        width: 28px;
        height: 24px;
        border: 1px solid color-mix(in srgb, CanvasText 12%, transparent);
        border-radius: 6px;
        background: color-mix(in srgb, CanvasText 5%, transparent);
        color: inherit;
        font: 15px/1 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        cursor: pointer;
        position: relative;
        z-index: 1;
      }
      .cti-hud-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        padding: 7px 9px;
        border-bottom: 1px solid color-mix(in srgb, CanvasText 12%, transparent);
        font-weight: 650;
        cursor: move;
        touch-action: none;
      }
      [data-cti-title] {
        cursor: pointer;
      }
      .cti-hud-tools {
        display: inline-flex;
        align-items: center;
        gap: 5px;
      }
      .cti-unit-group {
        display: inline-flex;
        align-items: center;
        gap: 2px;
        border: 1px solid color-mix(in srgb, CanvasText 12%, transparent);
        border-radius: 6px;
        padding: 2px;
        background: color-mix(in srgb, CanvasText 4%, transparent);
      }
      .cti-hud .cti-unit-button {
        width: auto;
        min-width: 30px;
        height: 20px;
        padding: 0 6px;
        border: 0;
        border-radius: 4px;
        background: transparent;
        font: 11px/1 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      }
      .cti-hud .cti-unit-button[data-active="true"] {
        background: color-mix(in srgb, CanvasText 12%, transparent);
      }
      .cti-hud[data-dragging="true"] {
        transition: none;
        opacity: 0.92;
      }
      .cti-hud-body {
        display: grid;
        gap: 4px;
        padding: 8px 9px;
        color: color-mix(in srgb, CanvasText 78%, transparent);
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        white-space: nowrap;
      }
      .cti-credit {
        margin-top: 3px;
        justify-self: end;
        text-align: right;
        color: color-mix(in srgb, CanvasText 44%, transparent);
        font: 10px/1.2 ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
      }
      .cti-hud[data-collapsed="true"] .cti-hud-body { display: none; }
      .cti-hud[data-collapsed="true"] .cti-unit-group { display: none; }
      .cti-reply-footer {
        margin-top: 8px;
        padding: 6px 8px;
        border: 1px solid color-mix(in srgb, CanvasText 12%, transparent);
        border-radius: 6px;
        background: color-mix(in srgb, CanvasText 5%, transparent);
        color: color-mix(in srgb, CanvasText 68%, transparent);
        font: 11px/1.35 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        overflow-wrap: anywhere;
      }
      .cti-reply-chip {
        display: block;
        box-sizing: border-box;
        width: 100%;
        max-width: 100%;
        margin-top: 6px;
        padding: 4px 7px;
        border: 1px solid color-mix(in srgb, CanvasText 12%, transparent);
        border-radius: 6px;
        background: color-mix(in srgb, CanvasText 5%, transparent);
        color: color-mix(in srgb, CanvasText 62%, transparent);
        font: 11px/1.25 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        white-space: normal;
        overflow-wrap: anywhere;
      }
      .cti-sidebar-tooltip {
        position: fixed;
        z-index: 2147483647;
        max-width: min(420px, calc(100vw - 24px));
        padding: 12px 14px;
        border: 1px solid color-mix(in srgb, CanvasText 14%, transparent);
        border-radius: 8px;
        background: color-mix(in srgb, Canvas 96%, transparent);
        color: CanvasText;
        box-shadow: 0 12px 36px color-mix(in srgb, CanvasText 18%, transparent);
        backdrop-filter: blur(16px);
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        word-break: normal;
        font: 15px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        pointer-events: none;
      }
      .cti-sidebar-credit {
        display: block;
        margin-top: 8px;
        text-align: right;
        color: color-mix(in srgb, CanvasText 44%, transparent);
        font: 11px/1.2 ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif;
      }
    `;
    if (style.textContent !== css) style.textContent = css;
  }
  function cleanOriginalTitle(value) {
    return String(value || '')
      .split(/\n{2,}(?=(?:Context|上下文)\s)/)[0]
      .replace(/\n?(?:Context|上下文)\s+[\s\S]*$/m, '')
      .trim();
  }
  function hideSidebarTooltip() {
    document.querySelector('.cti-sidebar-tooltip')?.remove();
  }
  function showSidebarTooltip(row, text) {
    hideSidebarTooltip();
    const tooltip = document.createElement('div');
    tooltip.className = 'cti-sidebar-tooltip';
    tooltip.lang = uiLanguage() === 'zh' ? 'zh-CN' : 'en';
    const content = document.createElement('div');
    content.textContent = text;
    const credit = document.createElement('span');
    credit.className = 'cti-sidebar-credit';
    credit.textContent = tr('madeBy');
    tooltip.append(content, credit);
    document.body.appendChild(tooltip);
    const rect = row.getBoundingClientRect();
    const tooltipRect = tooltip.getBoundingClientRect();
    const left = Math.min(window.innerWidth - tooltipRect.width - 12, Math.max(12, rect.right + 8));
    const top = Math.min(window.innerHeight - tooltipRect.height - 12, Math.max(12, rect.top + 30));
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }
  function installSidebarHoverDelegation() {
    const previous = window.__codexContextTokenInspectorSidebarDelegation;
    if (previous?.version === RUNTIME_VERSION) return;
    if (previous?.mouseover) document.removeEventListener('mouseover', previous.mouseover);
    if (previous?.mouseout) document.removeEventListener('mouseout', previous.mouseout);
    const mouseover = event => {
      const row = event.target?.closest?.(`[${SIDEBAR_HOVER_ATTR}]`);
      if (!row) return;
      setTimeout(() => showSidebarTooltip(row, row.getAttribute(SIDEBAR_HOVER_ATTR) || ''), 0);
    };
    const mouseout = event => {
      const row = event.target?.closest?.(`[${SIDEBAR_HOVER_ATTR}]`);
      if (!row) return;
      if (event.relatedTarget && row.contains(event.relatedTarget)) return;
      setTimeout(hideSidebarTooltip, 0);
    };
    document.addEventListener('mouseover', mouseover);
    document.addEventListener('mouseout', mouseout);
    window.__codexContextTokenInspectorSidebarDelegation = {
      version: RUNTIME_VERSION,
      mouseover,
      mouseout,
    };
  }
  function applyStoredHudPosition(root) {
    try {
      const position = JSON.parse(localStorage.getItem(POSITION_KEY) || 'null');
      if (!position || typeof position.left !== 'number' || typeof position.top !== 'number') return;
      root.style.left = `${Math.max(8, Math.min(window.innerWidth - 48, position.left))}px`;
      root.style.top = `${Math.max(8, Math.min(window.innerHeight - 32, position.top))}px`;
      root.style.right = 'auto';
      root.style.bottom = 'auto';
    } catch {}
  }
  function installHudDrag(root) {
    if (root.__ctiDragInstalled) return;
    root.__ctiDragInstalled = true;
    const head = root.querySelector('.cti-hud-head');
    let drag = null;
    const start = event => {
      if (event.target?.closest?.('[data-cti-toggle], [data-cti-unit], [data-cti-title]')) return;
      if (event.button !== undefined && event.button !== 0) return;
      const rect = root.getBoundingClientRect();
      drag = { dx: event.clientX - rect.left, dy: event.clientY - rect.top, x: event.clientX, y: event.clientY, moved: false };
      root.setAttribute('data-dragging', 'true');
      root.style.left = `${rect.left}px`;
      root.style.top = `${rect.top}px`;
      root.style.right = 'auto';
      root.style.bottom = 'auto';
      head.setPointerCapture?.(event.pointerId);
    };
    const move = event => {
      if (!drag) return;
      const width = root.offsetWidth || 48;
      const height = root.offsetHeight || 32;
      const left = Math.max(8, Math.min(window.innerWidth - width - 8, event.clientX - drag.dx));
      const top = Math.max(8, Math.min(window.innerHeight - height - 8, event.clientY - drag.dy));
      if (Math.abs(event.clientX - drag.x) + Math.abs(event.clientY - drag.y) > 3) {
        drag.moved = true;
      }
      root.style.left = `${left}px`;
      root.style.top = `${top}px`;
    };
    const end = () => {
      if (!drag) return;
      root.__ctiSuppressToggle = drag.moved;
      drag = null;
      root.removeAttribute('data-dragging');
      const rect = root.getBoundingClientRect();
      localStorage.setItem(POSITION_KEY, JSON.stringify({ left: rect.left, top: rect.top }));
    };
    head.addEventListener('pointerdown', start);
    head.addEventListener('pointermove', move);
    head.addEventListener('pointerup', end);
    head.addEventListener('pointercancel', end);
  }
  function keepTogglePosition(root, update) {
    const toggle = root.querySelector('[data-cti-toggle]');
    const before = toggle.getBoundingClientRect();
    update();
    const after = toggle.getBoundingClientRect();
    if (root.style.left && root.style.left !== 'auto') {
      const currentLeft = Number.parseFloat(root.style.left) || root.getBoundingClientRect().left;
      root.style.left = `${currentLeft + before.left - after.left}px`;
      const rect = root.getBoundingClientRect();
      localStorage.setItem(POSITION_KEY, JSON.stringify({ left: rect.left, top: rect.top }));
    }
  }
  function updateUnitButtons(root) {
    root.querySelectorAll('[data-cti-unit]').forEach(button => {
      button.setAttribute('data-active', String(button.getAttribute('data-cti-unit') === unitMode()));
    });
  }
  function updateHudLanguage(root) {
    const language = uiLanguage();
    const htmlLanguage = language === 'zh' ? 'zh-CN' : 'en';
    if (root.lang !== htmlLanguage) root.lang = htmlLanguage;
    const unitGroup = root.querySelector('.cti-unit-group');
    if (unitGroup?.getAttribute('aria-label') !== tr('tokenUnit')) {
      unitGroup?.setAttribute('aria-label', tr('tokenUnit'));
    }
    const rawButton = root.querySelector('[data-cti-unit="raw"]');
    if (rawButton && rawButton.textContent !== tr('rawUnit')) rawButton.textContent = tr('rawUnit');
    const toggle = root.querySelector('[data-cti-toggle]');
    const toggleLabel = root.getAttribute('data-collapsed') === 'true' ? tr('expandMonitor') : tr('collapseMonitor');
    if (toggle?.getAttribute('aria-label') !== toggleLabel) toggle?.setAttribute('aria-label', toggleLabel);
  }
  function ensureHud() {
    let root = document.getElementById(ROOT_ID);
    if (root) {
      applyStoredHudPosition(root);
      installHudDrag(root);
      updateUnitButtons(root);
      updateHudLanguage(root);
      return root;
    }
    root = document.createElement('section');
    root.id = ROOT_ID;
    root.className = 'cti-hud';
    root.setAttribute('data-collapsed', localStorage.getItem(COLLAPSE_KEY) === 'true' ? 'true' : 'false');
    root.innerHTML = `
      <div class="cti-hud-head">
        <span data-cti-title>Monitor</span>
        <div class="cti-hud-tools">
          <div class="cti-unit-group" aria-label="Token unit">
            <button class="cti-unit-button" type="button" data-cti-unit="raw">raw</button>
            <button class="cti-unit-button" type="button" data-cti-unit="k">K</button>
            <button class="cti-unit-button" type="button" data-cti-unit="m">M</button>
          </div>
          <button type="button" data-cti-toggle>−</button>
        </div>
      </div>
      <div class="cti-hud-body" data-cti-body></div>
    `;
    root.querySelectorAll('[data-cti-unit]').forEach(button => {
      button.addEventListener('pointerdown', event => event.stopPropagation());
      button.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        localStorage.setItem(UNIT_KEY, button.getAttribute('data-cti-unit'));
        applyAll(window.__codexContextTokenInspectorPayload);
      });
    });
    const titleButton = root.querySelector('[data-cti-title]');
    titleButton.addEventListener('pointerdown', event => {
      event.stopPropagation();
    });
    titleButton.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      if (root.getAttribute('data-collapsed') === 'true') {
        toggleHud(root);
      }
    });
    const toggleButton = root.querySelector('[data-cti-toggle]');
    toggleButton.addEventListener('pointerdown', event => {
      event.stopPropagation();
    });
    toggleButton.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      if (root.__ctiSuppressToggle) {
        root.__ctiSuppressToggle = false;
        return;
      }
      toggleHud(root);
    });
    toggleButton.addEventListener('pointerup', event => {
      if (!root.__ctiSuppressToggle) return;
      event.preventDefault();
      root.__ctiSuppressToggle = false;
    });
    function toggleHud(root) {
      keepTogglePosition(root, () => {
        const next = root.getAttribute('data-collapsed') !== 'true';
        root.setAttribute('data-collapsed', String(next));
        localStorage.setItem(COLLAPSE_KEY, String(next));
        root.querySelector('[data-cti-toggle]').textContent = next ? '+' : '−';
        updateHudTitle(root);
      });
    }
    document.body.appendChild(root);
    applyStoredHudPosition(root);
    installHudDrag(root);
    updateUnitButtons(root);
    updateHudLanguage(root);
    return root;
  }
  function applySidebar(summaries) {
    const byThread = new Map();
    summaries.forEach(item => {
      byThread.set(String(item.thread_id), item);
      (item.thread_keys || []).forEach(key => byThread.set(String(key), item));
    });
    document.querySelectorAll('[data-app-action-sidebar-thread-row]').forEach(row => {
      const id = rowThreadId(row);
      const item = byThread.get(String(id));
      if (!item) return;
      const existing = row.getAttribute('data-cti-original-title') || cleanOriginalTitle(row.getAttribute('title') || '');
      if (!row.hasAttribute('data-cti-original-title')) row.setAttribute('data-cti-original-title', existing);
      row.removeAttribute('title');
      row.setAttribute(SIDEBAR_HOVER_ATTR, summaryHover(item));
    });
  }
  function assistantNodes() {
    // Codex tasks and ChatGPT conversations currently use different turn
    // wrappers. Keep both paths so an app update can move a task between them.
    const selectors = [
      '[data-content-search-assistant-turn-key]',
      '[data-local-conversation-final-assistant]',
      '[data-chatgpt-conversation-turn="true"]',
    ];
    const seen = new Set();
    const nodes = [];
    for (const selector of selectors) {
      document.querySelectorAll(selector).forEach(node => {
        const element = node.closest('[data-content-search-assistant-turn-key]') ||
          node.closest('[data-chatgpt-conversation-turn="true"]') ||
          node;
        if (!seen.has(element)) {
          seen.add(element);
          nodes.push(element);
        }
      });
      if (nodes.length) break;
    }
    return nodes.filter(node => !node.closest(`#${ROOT_ID}`));
  }
  function actionRowForAssistant(node) {
    const turn = node.closest('[data-turn-key], [data-chatgpt-conversation-turn="true"]') || node;
    const sentTime = turn.querySelector('[data-assistant-message-sent-time]');
    if (sentTime?.parentElement) return sentTime.parentElement;
    const candidates = Array.from(turn.querySelectorAll('span, div')).filter(el => {
      if (el.closest(`#${ROOT_ID}`) || el.hasAttribute(CHIP_ATTR)) return false;
      const text = (el.textContent || '').trim();
      return /^Work(?:ing|ed) for /.test(text) || /\b\d{1,2}:\d{2}\s?(?:AM|PM)\b/.test(text);
    });
    const candidate = candidates.find(el => /^Work(?:ing|ed) for /.test((el.textContent || '').trim())) ||
      candidates.find(el => /\b\d{1,2}:\d{2}\s?(?:AM|PM)\b/.test((el.textContent || '').trim())) ||
      null;
    return candidate?.parentElement || null;
  }
  function assistantChipTargets() {
    const targetsByHost = new Map();
    assistantNodes().forEach(node => {
      const actionRow = actionRowForAssistant(node);
      const host = actionRow?.parentElement || node;
      if (!host) return;
      // Multi-step turns can expose several assistant wrappers for one native
      // action row. The action-row host is the visible reply boundary, so the
      // last wrapper for that host owns its single token chip.
      targetsByHost.set(host, { node, actionRow, host });
    });
    return Array.from(targetsByHost.values());
  }
  function directReplyChips(host) {
    return Array.from(host?.children || []).filter(child => child.hasAttribute(CHIP_ATTR));
  }
  function normalizedText(value) {
    return String(value || '')
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .replace(/[`*~]/g, '')
      .replace(/\s+/g, ' ')
      .trim();
  }
  function visibleItemForNode(node, index, items, used, visibleCount) {
    const nodeText = normalizedText(node.textContent);
    for (let itemIndex = 0; itemIndex < items.length; itemIndex += 1) {
      if (used.has(itemIndex)) continue;
      const prefix = normalizedText(items[itemIndex].textPrefix);
      if (prefix && nodeText.includes(prefix)) {
        used.add(itemIndex);
        return items[itemIndex];
      }
    }
    const fallbackStart = Math.max(0, items.length - visibleCount);
    const fallbackIndex = fallbackStart + index;
    if (items[fallbackIndex] && !used.has(fallbackIndex)) {
      used.add(fallbackIndex);
      return items[fallbackIndex];
    }
    return null;
  }
  function detailCandidates(payload) {
    if (payload.__ctiDetailCandidates) return payload.__ctiDetailCandidates;
    const details = new Map();
    if (payload.detail?.thread_id) details.set(String(payload.detail.thread_id), payload.detail);
    Object.values(payload.detailsByThread || {}).forEach(detail => {
      if (detail?.thread_id) details.set(String(detail.thread_id), detail);
    });
    payload.__ctiDetailCandidates = Array.from(details.values());
    return payload.__ctiDetailCandidates;
  }
  function detailPrefixes(detail) {
    if (detail.__ctiPrefixes) return detail.__ctiPrefixes;
    const items = detail?.assistantItems || [];
    detail.__ctiPrefixes = items
      .map((item, index) => ({ index, prefix: normalizedText(item.textPrefix) }))
      .filter(item => item.prefix.length >= 24);
    return detail.__ctiPrefixes;
  }
  function scoreDetailForNodes(detail, nodes) {
    if (!nodes.length) return 0;
    const prefixes = detailPrefixes(detail);
    if (!prefixes.length) return 0;
    let score = 0;
    const used = new Set();
    for (const node of nodes) {
      const nodeText = normalizedText(node.textContent);
      if (nodeText.length < 24) continue;
      for (const item of prefixes) {
        if (used.has(item.index)) continue;
        const matchScore = textMatchScore(nodeText, item.prefix);
        if (matchScore > 0) {
          used.add(item.index);
          score += matchScore;
          break;
        }
      }
    }
    return score;
  }
  function textChunks(value) {
    return normalizedText(value)
      .split(/[，。！？；：、,.!?;:\n\r()[\]{}<>《》"'“”‘’|]+/)
      .map(chunk => chunk.trim())
      .filter(chunk => chunk.length >= 6);
  }
  function textMatchScore(nodeText, prefix) {
    if (nodeText.includes(prefix)) return 100 + Math.min(prefix.length, 120);
    const nodeHead = nodeText.slice(0, Math.min(120, nodeText.length));
    if (prefix.includes(nodeHead)) return 80 + Math.min(nodeHead.length, 120);
    const prefixHead = prefix.slice(0, Math.min(80, prefix.length));
    if (nodeText.includes(prefixHead)) return 60 + Math.min(prefixHead.length, 80);

    let chunkScore = 0;
    let chunkMatches = 0;
    for (const chunk of textChunks(prefix)) {
      if (nodeText.includes(chunk)) {
        chunkMatches += 1;
        chunkScore += Math.min(chunk.length, 40);
      }
    }
    if (chunkMatches >= 2 || chunkScore >= 18) return chunkScore;

    chunkScore = 0;
    chunkMatches = 0;
    for (const chunk of textChunks(nodeText)) {
      if (prefix.includes(chunk)) {
        chunkMatches += 1;
        chunkScore += Math.min(chunk.length, 40);
      }
    }
    if (chunkMatches >= 2 || chunkScore >= 18) return chunkScore;
    return 0;
  }
  function detailForVisiblePage(payload) {
    const nodes = assistantNodes();
    if (!nodes.length) return null;
    const signature = nodes
      .map(node => normalizedText(node.textContent).slice(0, 180))
      .join('||');
    if (
      payload.__ctiVisibleMatchCache &&
      payload.__ctiVisibleMatchCache.signature === signature &&
      payload.__ctiVisibleMatchCache.threadId
    ) {
      const cached = detailCandidates(payload).find(
        detail => String(detail.thread_id) === String(payload.__ctiVisibleMatchCache.threadId)
      );
      if (cached) return cached;
    }
    let best = null;
    let bestScore = 0;
    for (const detail of detailCandidates(payload)) {
      const score = scoreDetailForNodes(detail, nodes);
      if (score > bestScore) {
        best = detail;
        bestScore = score;
      }
    }
    payload.__ctiVisibleMatchCache = {
      signature,
      threadId: bestScore > 0 ? best?.thread_id : null,
      score: bestScore,
    };
    return bestScore > 0 ? best : null;
  }
  function applyFooters(detail) {
    if (!detail) return;
    const targets = assistantChipTargets();
    const items = detail.assistantItems || [];
    const used = new Set();
    const keptChips = new Set();
    targets.forEach(({ node, actionRow, host }, index) => {
      const item = visibleItemForNode(node, index, items, used, targets.length);
      const text = item?.footer;
      if (!text) return;
      node.querySelector(`[${FOOTER_ATTR}]`)?.remove();
      const sessionRound = item.roundIndex || index + 1;
      const sessionTotalRounds = item.totalRounds || items.length || targets.length;
      const chipText = itemChip(item, sessionRound, sessionTotalRounds);
      const directChips = directReplyChips(host);
      // A v5 chip can be outside `node` after it is moved below the native
      // buttons. Look it up from the stable host first so refreshes reuse it.
      let chip = actionRow?.nextElementSibling?.hasAttribute(CHIP_ATTR)
        ? actionRow.nextElementSibling
        : directChips[0] || node.querySelector(`[${CHIP_ATTR}]`);
      if (!chip) {
        chip = document.createElement('div');
        chip.className = 'cti-reply-chip';
        chip.setAttribute(CHIP_ATTR, 'true');
      }
      keptChips.add(chip);
      chip.lang = uiLanguage() === 'zh' ? 'zh-CN' : 'en';
      if (actionRow?.parentElement === host) {
        // Keep Codex's fixed-height action row untouched. The chip is a sibling
        // immediately below it, so buttons and timestamps retain their layout.
        if (chip.parentElement !== host || chip.previousElementSibling !== actionRow) {
          actionRow.insertAdjacentElement('afterend', chip);
        }
      } else if (chip.parentElement !== host) {
        host.appendChild(chip);
      }
      if (chip.textContent !== chipText) chip.textContent = chipText;
      const title = itemTitle(item, sessionRound, sessionTotalRounds);
      if (chip.getAttribute('title') !== title) chip.setAttribute('title', title);
    });
    // Remove duplicates created by older runtimes and chips whose virtualized
    // reply host is no longer present. This also makes repeated refreshes
    // idempotent, preventing token rows from growing the scrollable content.
    document.querySelectorAll(`[${CHIP_ATTR}]`).forEach(chip => {
      if (!keptChips.has(chip)) chip.remove();
    });
  }
  function applyHud(payload, currentDetail = null) {
    const root = ensureHud();
    const body = root.querySelector('[data-cti-body]');
    updateHudTitle(root);
    const currentThreadId = currentDetail?.thread_id || activeThreadId() || payload.activeThreadId || null;
    const summaryForThread = threadId => {
      if (!threadId) return null;
      const keys = threadKeys(threadId);
      return payload.summaries.find(item =>
        keys.some(key => String(item.thread_id) === key || (item.thread_keys || []).includes(key))
      ) || null;
    };
    const selected =
      payload.summaries.find(item => String(item.thread_id) === String(currentDetail?.thread_id)) ||
      summaryForThread(currentThreadId) ||
      summaryForThread(root.__ctiSelectedThreadId) ||
      root.__ctiSelectedSummary ||
      ((payload.summaries || []).length === 1 ? payload.summaries[0] : null);
    if (!selected) {
      if (body.textContent !== tr('noRecords')) body.textContent = tr('noRecords');
      return;
    }
    root.__ctiSelectedThreadId = selected.thread_id;
    root.__ctiSelectedSummary = selected;
    root.__ctiSessionTotalTokens = selected.session_total_tokens;
    updateHudTitle(root);
    const turnBreakdown = joined([
      `${tr('inputShort')} ${token(selected.latest_turn_input_tokens)}`,
      `${tr('cachedShort')} ${token(selected.latest_turn_cached_input_tokens)}`,
      `${tr('outputShort')} ${token(selected.latest_turn_output_tokens)}`,
      `${tr('reasoningShort')} ${token(selected.latest_turn_reasoning_tokens)}`,
    ]);
    const sessionBreakdown = joined([
      `${tr('inputShort')} ${token(selected.session_input_tokens)}`,
      `${tr('cachedShort')} ${token(selected.session_cached_input_tokens)}`,
      `${tr('outputShort')} ${token(selected.session_output_tokens)}`,
      `${tr('reasoningShort')} ${token(selected.session_reasoning_tokens)}`,
    ]);
    const bodyHtml = `
      <div>${labeled('status', `${pressure(selected.latest_context_percent)} | ${tr('left')} ${token(remainingContext(selected))}`)}</div>
      <div>${labeled('context', `${token(selected.latest_context_tokens)} / ${token(selected.context_window)} ${parenthesized(pct(selected.latest_context_percent))}`)}</div>
      <div>${labeled('turn', `${token(selected.latest_turn_total_tokens)} ${parenthesized(turnBreakdown)}`)}</div>
      <div>${labeled('session', `${token(selected.session_total_tokens)} ${parenthesized(sessionBreakdown)}`)}</div>
      <div class="cti-credit">${tr('madeBy')}</div>
    `;
    if (body.innerHTML !== bodyHtml) body.innerHTML = bodyHtml;
    const toggle = root.querySelector('[data-cti-toggle]');
    toggle.textContent = root.getAttribute('data-collapsed') === 'true' ? '+' : '−';
    updateUnitButtons(root);
  }
  function updateHudTitle(root) {
    const title = root.querySelector('[data-cti-title]');
    if (!title) return;
    const collapsed = root.getAttribute('data-collapsed') === 'true';
    const total = root.__ctiSessionTotalTokens;
    const text = collapsed && total != null ? `${tr('monitor')} (ttk:${token(total)})` : tr('monitor');
    if (title.textContent !== text) title.textContent = text;
    updateHudLanguage(root);
  }
  function clearFooters() {
    document.querySelectorAll(`[${FOOTER_ATTR}]`).forEach(node => node.remove());
    document.querySelectorAll(`[${CHIP_ATTR}]`).forEach(node => node.remove());
  }
  function detailForCurrentThread(payload) {
    const details = payload.detailsByThread || {};
    for (const key of threadKeys(activeThreadId() || payload.activeThreadId)) {
      if (details[key]) return details[key];
    }
    return null;
  }
  function scheduleDetailApply(payload) {
    if (window.__codexContextTokenInspectorDetailTimer) {
      clearTimeout(window.__codexContextTokenInspectorDetailTimer);
    }
    if (window.__codexContextTokenInspectorIdleCallback && window.cancelIdleCallback) {
      window.cancelIdleCallback(window.__codexContextTokenInspectorIdleCallback);
      window.__codexContextTokenInspectorIdleCallback = null;
    }
    const run = () => {
    window.__codexContextTokenInspectorDetailTimer = null;
    const work = () => {
      if (window.__codexContextTokenInspectorApplying) return;
      window.__codexContextTokenInspectorApplying = true;
      try {
        const currentDetail = detailForCurrentThread(payload) || detailForVisiblePage(payload);
        payload.currentDetailThreadId = currentDetail?.thread_id || null;
        applyHud(payload, currentDetail);
        if (currentDetail) {
          applyFooters(currentDetail);
        } else {
          clearFooters();
        }
      } finally {
        setTimeout(() => { window.__codexContextTokenInspectorApplying = false; }, 0);
      }
    };
      if (window.requestIdleCallback) {
        window.__codexContextTokenInspectorIdleCallback = window.requestIdleCallback(work, { timeout: 900 });
      } else {
        setTimeout(work, 0);
      }
    };
    window.__codexContextTokenInspectorDetailTimer = setTimeout(run, 220);
  }
  function applyAll(payload) {
    window.__codexContextTokenInspectorApplying = true;
    try {
      payload.activeThreadId = activeThreadId() || payload.activeThreadId;
      applySidebar(payload.summaries || []);
      // The active sidebar row is the authoritative session identity. Visible
      // text matching remains a fallback for app builds that omit that marker.
      const currentDetail = detailForCurrentThread(payload) || detailForVisiblePage(payload);
      payload.currentDetailThreadId = currentDetail?.thread_id || null;
      applyHud(payload, currentDetail);
    } finally {
      setTimeout(() => { window.__codexContextTokenInspectorApplying = false; }, 0);
    }
    scheduleDetailApply(payload);
  }
  function installObserver(payload) {
    window.__codexContextTokenInspectorPayload = payload;
    if (window.__codexContextTokenInspectorObserver) return;
    let timer = null;
    const observer = new MutationObserver(records => {
      if (window.__codexContextTokenInspectorApplying) return;
      const activeChanged = records.some(record =>
        record.type === 'attributes' &&
        (record.attributeName === 'data-app-action-sidebar-thread-active' || record.attributeName === 'aria-current')
      );
      // Session switches deserve a fast path. Ordinary render churn is batched
      // to avoid repeatedly walking the message tree while a response streams.
      if (timer && !activeChanged) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        applyAll(window.__codexContextTokenInspectorPayload);
      }, activeChanged ? 80 : 300);
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['data-app-action-sidebar-thread-active', 'aria-current'],
    });
    window.__codexContextTokenInspectorObserver = observer;
  }

  function resetStaleRuntime() {
    if (!runtimeChanged) return;
    window.__codexContextTokenInspectorObserver?.disconnect();
    window.__codexContextTokenInspectorObserver = null;
    hideSidebarTooltip();
    if (window.__codexContextTokenInspectorDetailTimer) {
      clearTimeout(window.__codexContextTokenInspectorDetailTimer);
      window.__codexContextTokenInspectorDetailTimer = null;
    }
    if (window.__codexContextTokenInspectorIdleCallback && window.cancelIdleCallback) {
      window.cancelIdleCallback(window.__codexContextTokenInspectorIdleCallback);
      window.__codexContextTokenInspectorIdleCallback = null;
    }
    // Position, collapse state, and unit remain in localStorage and are restored
    // when the versioned HUD is recreated.
    document.getElementById(ROOT_ID)?.remove();
  }

  resetStaleRuntime();
  ensureDefaultUnit();
  ensureStyle();
  installSidebarHoverDelegation();
  installObserver(payload);
  applyAll(payload);
  return {
    ok: true,
    summaries: (payload.summaries || []).length,
    activeThreadId: activeThreadId() || payload.activeThreadId,
    selectedThreadId: payload.selectedThreadId,
    currentDetailThreadId: payload.currentDetailThreadId || null,
    assistantNodes: assistantNodes().length,
    replyChips: document.querySelectorAll(`[${CHIP_ATTR}]`).length,
  };
})
"""


def inject_once(client: CDPClient, roots: list[str], limit: int, detail_limit: int) -> Any:
    state = runtime_state(client)
    payload = build_payload(roots, limit, state.get("activeThreadId"), detail_limit=detail_limit)
    expression = f"({INJECTION_SCRIPT})({json.dumps(payload, ensure_ascii=False)})"
    return client.evaluate(expression)


def composer_session(paths: list[str], thread: str, *, search_all: bool = True) -> Path | None:
    """Check UUIDv7 day folders and flat archives before scanning older layouts."""
    if not inspector.THREAD_ID_PATTERN.fullmatch(thread):
        return None
    thread = thread.lower()
    roots = [Path(p).expanduser() for p in paths]
    day_dirs = []
    if thread[14] == "7":
        epoch = int(thread.replace("-", "")[:12], 16) / 1000
        try:
            for convert in (time.localtime, time.gmtime):
                day = time.strftime("%Y/%m/%d", convert(epoch))
                day_dirs.extend(root / day for root in roots)
        except (OverflowError, OSError, ValueError):
            pass

    def matches(path: Path) -> bool:
        stem = path.stem.lower()
        return (stem == thread or stem.endswith("-" + thread)) and path.suffix.lower() == ".jsonl" and (
            not path.is_symlink() and path.is_file()
        )

    for folder in dict.fromkeys(day_dirs + roots):
        candidates = (folder,) if folder.is_file() else folder.glob("*" + thread + ".jsonl")
        for path in candidates:
            if matches(path):
                return path
    if search_all:
        for root in roots:
            for path in root.rglob("*.jsonl"):
                if matches(path):
                    return path
    return None


class ComposerInjection:
    VERSION = 9

    def __init__(self, roots: list[str]):
        self.roots = roots
        self.quota = composer_metrics.QuotaSource()
        self.script = (SCRIPT_DIR / "composer_status.js").read_text(encoding="utf-8")
        self.thread = None
        self._reset_session()

    def _reset_session(self) -> None:
        self.reader = composer_metrics.SessionMetrics()
        self.path = None
        self.file_state = None
        self.metrics = {}
        self.next_lookup = 0.0

    def _refresh_session(self, thread: str | None) -> str:
        if self.thread != thread:
            self.thread = thread
            self._reset_session()
        if not thread:
            return "no-thread"

        try:
            if self.path is None:
                # A composer often gets its ID before the first log is created.
                # Retry the expected directories on every tick, but throttle tree walks.
                now = time.monotonic()
                search_all = now >= self.next_lookup
                self.path = composer_session(self.roots, thread, search_all=search_all)
                if self.path is None:
                    if search_all:
                        self.next_lookup = now + 10
                    return "awaiting-log"
            info = self.path.lstat()
            if not stat.S_ISREG(info.st_mode):
                self._reset_session()
                return "unavailable"
            key = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if key != self.file_state or self.reader.pricing_changed():
                self.metrics = self.reader.read(self.path)
                self.file_state = key
        except OSError as exc:
            # A busy, moved or archived file must not disconnect the renderer
            # or replay a partly applied increment on top of the same counters.
            self._reset_session()
            return "awaiting-log" if isinstance(exc, FileNotFoundError) else "unavailable"
        usage_fields = ("total", "context", "cache", "tps", "contextUsedTokens")
        if any(self.metrics.get(name) is not None for name in usage_fields):
            return "ready"
        return "awaiting-usage"

    def inject(self, client: CDPClient, *, wait_for_quota: bool = False) -> Any:
        state = client.evaluate("window.__codexMonitorComposerStatus?.state?.() ?? null")
        if not isinstance(state, dict) or state.get("version") != self.VERSION:
            state = client.evaluate(f"({self.script})(null)")
        active = state.get("activeThreadId") if isinstance(state, dict) else None
        active = normalize_thread_id(active.lower()) if isinstance(active, str) else ""
        thread = active if inspector.THREAD_ID_PATTERN.fullmatch(active) else None
        session_state = self._refresh_session(thread)
        payload = {"thread": thread, "sessionState": session_state,
                   "metrics": self.metrics, "quota": self.quota.poll(wait_for_quota)}
        encoded = json.dumps(payload, allow_nan=False)
        return client.evaluate(f"window.__codexMonitorComposerStatus?.update?.({encoded}) ?? null")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Codex DevTools port.")
    parser.add_argument("--limit", type=int, default=100, help="Maximum recent sessions to inspect.")
    parser.add_argument(
        "--detail-limit",
        type=int,
        default=DETAIL_SESSION_LIMIT,
        help="Maximum recent sessions to parse for per-message chips.",
    )
    parser.add_argument("--interval", type=float, default=10.0, help="Refresh interval in seconds.")
    parser.add_argument("--once", action="store_true", help="Inject once and exit.")
    parser.add_argument("--quiet", action="store_true", help="Suppress successful refresh output.")
    parser.add_argument("--composer-only", action="store_true",
                        help="Show only the inline composer status bar, without the floating HUD.")
    parser.add_argument("--status-file", type=Path,
                        help="Report the composer worker PID and its display state to the launcher.")
    parser.add_argument("--owner-pid", type=int, help="Verify the Windows listener and stop when its process exits.")
    parser.add_argument(
        "paths",
        nargs="*",
        help="Session JSONL files or directories. Defaults to ~/.codex/sessions and archived_sessions.",
    )
    return parser


def owner_alive(pid: int | None) -> bool:
    if not pid or os.name != "nt":
        return True
    import _winapi
    try:
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    except OSError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not math.isfinite(args.interval) or args.interval <= 0:
        parser.error("--interval must be a positive, finite number")
    if args.owner_pid is not None and not 1 <= args.owner_pid <= 0xffffffff:
        parser.error("--owner-pid must be a positive Windows process ID")
    roots = args.paths or [str(path) for path in inspector.DEFAULT_ROOTS]
    client: CDPClient | None = None
    composer = ComposerInjection(roots) if args.composer_only else None
    last_error: str | None = None
    last_status = None

    def report_status(status: str) -> None:
        nonlocal last_status
        if not composer or not args.status_file or status == last_status:
            return
        try:
            args.status_file.write_text(f"{os.getpid()} {status}\n", encoding="ascii")
            last_status = status
        except OSError:
            # Diagnostics should never disable the bar.
            pass

    try:
        while True:
            try:
                if not owner_alive(args.owner_pid):
                    return 0
                if client is None:
                    target = select_target(devtools_targets(args.port, args.owner_pid))
                    client = CDPClient(str(target["webSocketDebuggerUrl"]), owner_pid=args.owner_pid)
                result = (composer.inject(client, wait_for_quota=args.once) if composer else
                          inject_once(client, roots, args.limit, args.detail_limit))
                if composer:
                    if isinstance(result, dict) and result.get("attached") and result.get("visible"):
                        report_status("clipped" if result.get("clipped") else "attached")
                    else:
                        report_status("waiting")
                if not args.quiet:
                    print(json.dumps(result, ensure_ascii=False), flush=True)
                last_error = None
            except (CDPError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
                if client is not None:
                    client.close()
                    client = None
                if args.once:
                    raise

                report_status("reconnecting")
                if not owner_alive(args.owner_pid):
                    return 0
                # The endpoint may briefly disappear during a renderer reload.
                # The Windows launcher supplies a lifetime bound for retries.
                if not args.owner_pid or os.name != "nt":
                    try:
                        devtools_targets(args.port)
                    except CDPError:
                        return 1
                message = f"Codex Monitor reconnecting after CDP error: {exc}"
                if message != last_error and sys.stderr is not None:
                    print(message, file=sys.stderr, flush=True)
                    last_error = message
                time.sleep(min(max(args.interval, 0.2), 2.0))
                continue
            if args.once:
                break
            time.sleep(args.interval)
    finally:
        if client is not None:
            client.close()
        if composer:
            report_status("stopped")
            composer.quota.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
