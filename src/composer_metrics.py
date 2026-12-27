"""Local session metrics and the Codex App Server account quota for the composer."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Timer

import context_token_inspector as inspector


_BLOCK_BYTES = 256 * 1024
_MAX_EVENT_BYTES = 1024 * 1024
_SAFE_INTEGER = 2**53 - 1  # Exact in the renderer as well as in Python.
_QUOTA_TIMEOUT = 15
_QUOTA_INTERVAL = 60
_QUOTA_MAX_AGE = 300


def _count(value):
    return value if type(value) is int and 0 <= value <= _SAFE_INTEGER else None


def _usage(info):
    value = info.get("total_token_usage")
    return value if isinstance(value, dict) else {}


def _event(line: bytes) -> dict | None:
    # Avoid decoding large tool results, images and unrelated transcript text.
    if len(line) > _MAX_EVENT_BYTES or b'"event_msg"' not in line:
        return None
    if not any(key in line for key in (b'"token_count"', b'"task_started"', b'"item_completed"')):
        return None
    try:
        row = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(row, dict) or row.get("type") != "event_msg":
        return None
    event = row.get("payload")
    if not isinstance(event, dict):
        return None
    kind = event.get("type")
    if kind == "task_started":
        return event
    if kind == "token_count":
        info = inspector.token_count_payload(row)
        if info and any(_count(_usage(info).get(name)) is not None
                        for name in ("input_tokens", "output_tokens", "total_tokens")):
            return event
    if kind == "item_completed":
        item = event.get("item")
        if isinstance(item, dict) and item.get("type") in ("AgentMessage", "Reasoning"):
            return {name: event.get(name)
                    for name in ("type", "turn_id", "started_at_ms", "completed_at_ms")}
    return None


def _recent_events(handle, start: int, end: int) -> tuple[list[dict], int]:
    """Read only adjacent complete events, newest first. Stop at the prior usage."""
    events = []
    have_start = False
    position = offset = end
    carry = b""
    last_line = True
    while position > start:
        size = min(position - start, _BLOCK_BYTES)
        position -= size
        handle.seek(position)
        lines = (handle.read(size) + carry).split(b"\n")
        if position > start:
            # A single tool result can span many blocks. Bound the retained suffix.
            carry = lines.pop(0)[:_MAX_EVENT_BYTES + 1]
        for line in reversed(lines):
            event = _event(line)
            if last_line:
                # A partial final row may include half a UTF-8 code point. Read it
                # again after the writer appends the rest, even on the first poll.
                if line and event is None:
                    offset -= len(line)
                last_line = False
            if event is None:
                continue
            events.append(event)
            if have_start and event["type"] == "token_count":
                return events, offset
            if event["type"] == "task_started":
                have_start = True
    return events, offset


class SessionMetrics:
    """One active JSONL file. Retain numeric counters and turn timing, never messages."""

    def __init__(self):
        self._reset(None)

    def _reset(self, source):
        self._source = source
        self._size = self._offset = 0
        self._mtime = None
        self._marker = None
        self._latest = {}
        self._turn = None
        self._baseline = None
        self._windows = []
        self._elapsed = 0

    def _add_window(self, start: int, end: int):
        # Keep disjoint spans. Chronological inserts append, late or duplicate
        # completion events merge with only the affected neighbours.
        spans = self._windows
        i = bisect_left(spans, (start, 0))
        if i and spans[i - 1][1] >= start:
            i -= 1
        j = i
        while j < len(spans) and spans[j][0] <= end:
            left, right = spans[j]
            self._elapsed -= right - left
            start, end = min(start, left), max(end, right)
            j += 1
        spans[i:j] = [(start, end)]
        self._elapsed += end - start

    def read(self, path: Path) -> dict:
        with path.open("rb") as handle:
            stat = os.fstat(handle.fileno())
            source = (path, stat.st_dev, stat.st_ino)
            size = stat.st_size
            if (source != self._source or size < self._size
                    or (size == self._size and stat.st_mtime_ns != self._mtime)
                    or (size > self._size and self._marker != self._checkpoint(handle, self._size))):
                self._reset(source)
            events, offset = _recent_events(handle, self._offset, size)
            self._marker = self._checkpoint(handle, size)
        self._size, self._mtime, self._offset = size, stat.st_mtime_ns, offset
        for event in reversed(events):
            kind = event["type"]
            if kind == "task_started":
                self._turn = event.get("turn_id")
                self._baseline = _count(_usage(self._latest).get("output_tokens")) if self._latest else 0
                self._windows.clear()
                self._elapsed = 0
            elif kind == "token_count":
                self._latest = event["info"]
            elif self._baseline is not None and (self._turn is None or event.get("turn_id") == self._turn):
                start, end = _count(event.get("started_at_ms")), _count(event.get("completed_at_ms"))
                if start and end and start < end:
                    self._add_window(start, end)
        return self._summary()

    @staticmethod
    def _checkpoint(handle, size: int) -> int:
        # Detect truncation followed by a fast rewrite past our previous offset,
        # without caching any transcript contents.
        length = min(128, size)
        handle.seek(size - length)
        return hash(handle.read(length))

    def _summary(self) -> dict:
        usage = _usage(self._latest)
        last = self._latest.get("last_token_usage")
        window = _count(self._latest.get("model_context_window"))
        context = inspector.pct(_count(last.get("input_tokens")), window) if isinstance(last, dict) else None
        inputs = _count(usage.get("input_tokens"))
        output = _count(usage.get("output_tokens"))
        cache = inspector.pct(_count(usage.get("cached_input_tokens")), inputs)
        total = _count(usage.get("total_tokens"))
        if total is None and inputs is not None and output is not None:
            total = _count(inputs + output)

        # Output is cumulative. A new task starts with a clean clock, including
        # when its first item arrives before its first token_count.
        speed = None
        if output is not None and self._baseline is not None:
            delta = output - self._baseline
            elapsed = self._elapsed
            if elapsed and 0 < delta * 1000 < 100_000 * elapsed:
                speed = round(delta * 1000 / elapsed, 1)
        return {"tps": speed, "total": total, "cache": bounded_percent(cache), "context": bounded_percent(context)}


def session_metrics(path: Path) -> dict:
    return SessionMetrics().read(path)


def bounded_percent(value: float | None) -> float | None:
    return None if value is None else max(0, min(100, value))


def parse_quota(result: dict) -> dict:
    buckets = result.get("rateLimitsByLimitId")
    preferred = buckets.get("codex") if isinstance(buckets, dict) else None
    limits = preferred if isinstance(preferred, dict) else result.get("rateLimits")
    quota = {}
    if not isinstance(limits, dict) or limits.get("limitId") not in (None, "codex"):
        return quota
    names = {300: "fiveHour", 10080: "weekly"}
    for key in ("primary", "secondary"):
        window = limits.get(key)
        if not isinstance(window, dict):
            continue
        duration = window.get("windowDurationMins")
        label = names.get(duration) if type(duration) is int else None
        used = window.get("usedPercent")
        if label and type(used) in (int, float) and 0 <= used <= _SAFE_INTEGER:
            reset = window.get("resetsAt")
            quota[label] = {
                "remaining": 100 - math.ceil(min(100, used)),
                "resetsAt": reset if type(reset) is int and 0 < reset <= 253402300799 else None,
            }
    return quota


def find_cli() -> str | None:
    for path in (os.environ.get("CODEX_MONITOR_CLI"), os.environ.get("CODEX_APP_RUNTIME_CLI_PATH")):
        if path and Path(path).is_absolute() and Path(path).is_file():
            return path
    # Some Windows Python versions prepend the working directory to which().
    # Only use executables from explicitly configured absolute PATH locations.
    for directory in os.get_exec_path():
        folder = Path(directory.strip('"'))
        if folder.is_absolute():
            path = shutil.which(str(folder / "codex"))
            if path:
                return path
    return None


def _receive_quota(lines) -> dict | None:
    for line in lines:
        try:
            reply = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(reply, dict) and reply.get("id") == 2:
            result = reply.get("result")
            return parse_quota(result) if isinstance(result, dict) else None
    return None


def read_quota(cli: str) -> dict | None:
    requests = [
        {"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "codex-monitor-composer", "version": "1.0"},
        }},
        {"method": "initialized"},
        {"id": 2, "method": "account/rateLimits/read"},
    ]
    env = os.environ.copy()
    env.pop("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", None)
    try:
        with subprocess.Popen(
            [cli, "app-server"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            # app-server requires stdin to stay open until the response. Bound
            # both writing and reading without waiting for a nested thread pool.
            timeout = Timer(_QUOTA_TIMEOUT, process.kill)
            timeout.start()
            try:
                for request in requests:
                    process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
                return _receive_quota(process.stdout)
            finally:
                timeout.cancel()
                if process.poll() is None:
                    process.kill()
    except (OSError, TimeoutError, ValueError):
        return None


def _query(cli: str):
    return read_quota(cli), time.monotonic()


class QuotaSource:
    def __init__(self):
        self.cli = find_cli()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.value = {}
        self.updated = None
        self.next_query = 0.0

    def _collect(self):
        try:
            value, completed = self.pending.result()
            if value is not None:
                self.value = value
                self.updated = completed
        except Exception:
            # A failed optional CLI request must not disable local session metrics.
            pass
        finally:
            self.pending = None

    def poll(self, wait: bool = False) -> dict:
        if self.pending is not None and self.pending.done():
            self._collect()
        now = time.monotonic()
        if self.cli and self.pending is None and now >= self.next_query:
            self.pending = self.worker.submit(_query, self.cli)
            self.next_query = now + _QUOTA_INTERVAL
        if wait and self.pending is not None:
            self._collect()
        if self.updated is None or time.monotonic() - self.updated >= _QUOTA_MAX_AGE:
            return {}
        now_epoch = time.time()
        return {name: value for name, value in self.value.items()
                if not value["resetsAt"] or value["resetsAt"] > now_epoch}

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)
