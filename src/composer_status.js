((payload) => {
  const id = "codex-monitor-composer-status";
  const key = "__codexMonitorComposerStatus";
  const version = 8;
  const previous = window[key];
  if (previous?.version === version) return payload === null ? previous.state() : previous.update(payload);
  previous?.dispose?.();
  previous?.observer?.disconnect();
  document.getElementById(id)?.remove();

  const composer = "[data-codex-composer-root], [data-codex-composer]";
  const trailing = "[data-composer-trailing-controls]";
  const footer = '[data-composer-footer-responsive], [class*="ComposerFooter-"]';
  const portal = "[data-above-composer-portal]";
  const portalThread = "[data-above-composer-conversation-id]";
  const flex = el => el && ["flex", "inline-flex"].includes(getComputedStyle(el).display);
  function laidOut(el) {
    return el.id !== id && (el.getClientRects().length > 0 ||
      (getComputedStyle(el).display === "contents" && [...el.children].some(laidOut)));
  }

  function placement() {
    const end = [...document.querySelectorAll(trailing)].find(el =>
      el.closest(composer) && getComputedStyle(el).visibility === "visible" && [...el.children].some(laidOut));
    if (end) {
      const root = end.closest(composer);
      const group = [...end.children].find(el => el.id !== id &&
        el.matches("div:not([role=button]), span:not([role=button])") && flex(el) && laidOut(el));
      if (group) return {root, row: group};
      if (flex(end)) return {root, row: end};
      if (flex(end.parentElement)) return {root, row: end.parentElement, before: end};
    }
    const row = [...document.querySelectorAll(footer)].find(el =>
      el.closest(composer) && laidOut(el) && flex(el) && getComputedStyle(el).visibility === "visible");
    return row ? {root: row.closest(composer), row} : null;
  }

  const threadId = value => value?.match(/^(?:local:)?([\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})$/i)?.[1]?.toLowerCase() || null;
  function currentThread(place) {
    if (!place) return null;
    // Cached conversations can keep a hidden composer mounted. The portal belongs to this composer.
    const marker = place.root.querySelector(portalThread) || place.root.querySelector(portal);
    const conversation = place.root.closest("[data-conversation-id]");
    if (marker || conversation) {
      return threadId(marker?.getAttribute("data-above-composer-conversation-id")) ||
        threadId(conversation?.getAttribute("data-conversation-id"));
    }
    const row = document.querySelector('[data-app-action-sidebar-thread-row][data-app-action-sidebar-thread-active="true"]') ||
      document.querySelector('[data-app-action-sidebar-thread-row][aria-current="page"]') ||
      document.querySelector('[data-app-action-sidebar-thread-active="true"]') ||
      document.querySelector('[data-app-action-sidebar-thread-row][data-app-action-sidebar-thread-active]:not([data-app-action-sidebar-thread-active="false"])');
    return threadId(row?.getAttribute("data-app-action-sidebar-thread-id")) ||
      threadId(row?.querySelector("[data-app-action-sidebar-thread-id]")?.getAttribute("data-app-action-sidebar-thread-id"));
  }
  const state = () => ({version, activeThreadId: currentThread(placement())});

  // Static markup only. All runtime values are assigned as text or bounded percentages.
  function make(tag, parent, cls = "") {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    parent?.append(node);
    return node;
  }
  const span = (parent, cls) => make("span", parent, cls);
  const put = (node, value) => { if (node.textContent !== value) node.textContent = value; };
  const icons = {
    cost: "M8 1.7v12.6m3-10.1H6.5a2 2 0 0 0 0 4h3a2 2 0 1 1 0 4H5",
    speed: "M9.4 1.4 3 9h4.3l-.8 5.6L13 6.8H8.7z",
    tokens: "m8 1.8 6.2 3.1L8 8 1.8 4.9zM1.8 8 8 11.1 14.2 8M1.8 11.1 8 14.2l6.2-3.1",
    cache: "M2.3 5.5a5.9 5.9 0 1 1-.1 4.7M2.2 2.3v3.5h3.5m0 2.2 1.6 1.7 3.2-3.4",
    context: "M14.1 8A6.1 6.1 0 1 1 8 1.9v6.1zM10.8 2.5a6 6 0 0 1 2.7 2.7",
    clock: "M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0M8 4.6V8l2.2 1.3"
  };
  function icon(parent, name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", icons[name]);
    svg.append(path);
    parent.append(svg);
  }

  const strip = span(null);
  strip.id = id;
  strip.tabIndex = 0;
  strip.setAttribute("role", "group");
  const line = span(strip, "cm-line");
  const panel = make("div", document.body);
  panel.id = id + "-detail";
  panel.setAttribute("role", "tooltip");
  strip.setAttribute("aria-describedby", panel.id);
  const style = make("style", document.head);
  style.textContent = `
    #${id}, #${panel.id} {
      --ink:#303844; --secondary:#626d7e; --blue:#3266c8; --track:#e6ebf3; --surface:#fff;
      --line:rgba(55,70,98,.13); --tint:rgba(70,105,170,.075); --warning:#ad590e;
      font-family:inherit;font-variant-numeric:tabular-nums;box-sizing:border-box;
      color:var(--ink);font-weight:500;letter-spacing:normal;white-space:nowrap;text-align:start;
    }
    #${id}[data-dark], #${panel.id}[data-dark] {
      --ink:#edf0f6;--secondary:#b1bac8;--blue:#8aafff;--track:#3b4554;--surface:#25282f;
      --line:rgba(221,229,246,.13);--tint:rgba(163,193,255,.1);--warning:#ffb369;
    }
    #${id} {display:inline-flex;align-items:center;justify-content:center;flex:0 1 var(--cm-size,auto);
      min-width:0;max-width:100%;overflow:hidden;height:24px;line-height:16px;font-size:11.5px;
      margin-inline:3px;border-radius:7px;cursor:default;transition:background-color 160ms ease;}
    #${id}:is(:hover,:focus-visible,[data-open]) {background:var(--tint)}
    #${id}:focus-visible {outline:1.5px solid var(--blue);outline-offset:1px}
    #${id} .cm-line, #${id} .cm-item {display:inline-flex;align-items:center;flex:none}
    #${id} .cm-line {gap:9px;padding-inline:5px}
    #${id} .cm-item {gap:4px}
    #${id} .cm-item:is(.speed,.cache)::before {content:"";width:1px;height:10px;background:var(--line);margin-inline-end:5px}
    #${id} .cm-label {color:var(--secondary);font-size:11px}
    #${id} .cm-value, #${panel.id} .cm-value {font-weight:600}
    #${id} .cm-item:nth-child(-n+2) .cm-value, #${id} .speed svg {color:var(--blue)}
    #${id} .cm-item[data-low] .cm-value, #${panel.id} [data-low] {--blue:var(--warning)}
    #${id} .cm-ring {width:12px;height:12px;border-radius:50%;background:conic-gradient(var(--blue) var(--p),var(--track) 0);
      mask:radial-gradient(closest-side,transparent 59%,#000 67%);flex:none}
    #${id} svg, #${panel.id} svg {display:block;width:14px;height:14px;flex:none;stroke:currentColor;
      stroke-width:1.45;stroke-linecap:round;stroke-linejoin:round;fill:none;}
    #${id} svg {width:12px;height:12px}
    #${id} .cache svg, #${id} .tokens svg, #${id} .cm-mini {display:none}
    #${id}[data-fit] .cm-line {gap:6px;padding-inline:3px}
    #${id}[data-fit] .cm-item {gap:3px}
    #${id}[data-fit] .cm-item::before {display:none}
    #${id}[data-fit]:not([data-fit="snug"]) .cache svg, #${id}[data-fit="short"] .tokens svg {display:block;color:var(--secondary)}
    #${id}[data-fit]:not([data-fit="snug"]) :is(.cache,.context) .cm-label {display:none}
    #${id}:is([data-fit="short"],[data-fit="quota"],[data-fit="mini"]) .cm-line {font-size:11px}
    #${id}[data-fit="short"] :is(.speed,.tokens) .cm-label, #${id}[data-fit="quota"] .cm-item:nth-child(n+3),
    #${id}[data-fit="mini"] .cm-item {display:none}
    #${id}[data-fit="mini"] .cm-mini {display:flex;color:var(--blue)}
    #${panel.id} {position:fixed;z-index:1000;width:min(302px,calc(100vw - 20px));padding:16px 17px 15px;
      max-height:calc(100vh - 20px);overflow:auto;border-radius:16px;background:var(--surface);
      border:1px solid var(--line);box-shadow:0 12px 36px -6px rgba(18,31,55,.17),0 2px 7px rgba(18,31,55,.06);
      font-size:12px;line-height:18px;visibility:hidden;pointer-events:none;opacity:0;
      transform:translateY(var(--offset,4px));transition:opacity 130ms ease,transform 160ms ease,visibility 0s 160ms}
    #${panel.id}[data-open] {visibility:visible;pointer-events:auto;opacity:1;transform:translateY(0);
      transition:opacity 145ms ease,transform 185ms cubic-bezier(.2,.8,.2,1)}
    #${panel.id} .cm-heading {font-size:13px;font-weight:650;margin:0 0 11px}
    #${panel.id} .cm-detail {display:flex;align-items:center;gap:7px}
    #${panel.id} .cm-reset {margin-inline-start:auto;display:flex;align-items:center;gap:4px;font-size:11px;color:var(--secondary)}
    #${panel.id} .cm-reset svg {width:12px;height:12px}
    #${panel.id} .cm-quota .cm-value {color:var(--blue)}
    #${panel.id} .cm-track {height:5px;border-radius:3px;background:var(--track);margin:6px 0 12px;overflow:hidden}
    #${panel.id} .cm-progress {display:block;width:100%;height:100%;background:var(--blue);border-radius:3px;
      transform-origin:left;transform:scaleX(var(--amount,0));transition:transform 240ms ease}
    #${panel.id} .cm-heading.cm-section {padding-top:13px;border-top:1px solid var(--line);margin-top:16px}
    #${panel.id} .cm-stat {color:var(--secondary);margin-top:9px}
    #${panel.id} .cm-stat .cm-value {margin-inline-start:auto;color:var(--ink)}
    @media (prefers-reduced-motion:reduce) {#${id},#${panel.id},#${panel.id}[data-open],#${panel.id} .cm-progress {transition:none}}
  `;
  const fields = ["hour", "week", "speed", "tokens", "cache", "context"].map((name, i) => {
    const node = span(line, "cm-item " + name);
    if (i >= 2 && i <= 4) icon(node, name);
    const ring = i === 5 && span(node, "cm-ring");
    const label = span(node, "cm-label");
    const value = span(node, "cm-value");
    if (i === 2 || i === 3) node.append(label);
    return {name, node, label, value, ring};
  });
  icon(span(line, "cm-mini"), "speed");
  const heading = make("div", panel, "cm-heading");
  const limits = [0, 1].map(() => {
    const node = make("div", panel, "cm-quota");
    const row = make("div", node, "cm-detail");
    const name = span(row);
    const value = span(row, "cm-value");
    const reset = span(row, "cm-reset");
    icon(reset, "clock");
    const time = span(reset);
    const progress = span(make("div", node, "cm-track"), "cm-progress");
    return {node, name, value, time, progress};
  });
  const section = make("div", panel, "cm-heading cm-section");
  const stats = ["speed", "tokens", "cost", "cache", "context"].map(name => {
    const row = make("div", panel, "cm-detail cm-stat");
    icon(row, name);
    return {label: span(row), value: span(row, "cm-value")};
  });

  const number = new Intl.NumberFormat("en", {maximumFractionDigits: 1});
  const compact = new Intl.NumberFormat("en", {notation: "compact", maximumFractionDigits: 1});
  const dollars = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const clock = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit"});
  const percent = n => Number.isFinite(n) ? number.format(n) + "%" : "—";
  const bounded = n => Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : 0;
  const darkScheme = matchMedia("(prefers-color-scheme: dark)");
  const events = new AbortController();
  const listen = (target, name, fn, capture = false) =>
    target.addEventListener(name, fn, {capture, signal: events.signal});
  let opening, closing, frame, lastData, lastWidth, lastLang, current = {}, open = false;
  function position() {
    if (!open) return;
    const r = strip.getBoundingClientRect();
    if (!r.width || !r.height || r.bottom < 0 || r.top > innerHeight) return close();
    const w = panel.offsetWidth;
    const h = panel.offsetHeight;
    const above = r.top >= h + 18 || r.top > innerHeight - r.bottom;
    const clamp = (v, max) => Math.round(Math.max(10, Math.min(v, max - 10))) + "px";
    panel.style.left = clamp(r.left + (r.width - w) / 2, innerWidth - w);
    panel.style.top = clamp(above ? r.top - h - 8 : r.bottom + 8, innerHeight - h);
    panel.style.setProperty("--offset", above ? "4px" : "-4px");
  }
  function close() {
    clearTimeout(opening);
    clearTimeout(closing);
    open = false;
    strip.removeAttribute("data-open");
    panel.removeAttribute("data-open");
  }
  function show() {
    clearTimeout(opening);
    clearTimeout(closing);
    open = true;
    position();
    if (open) {
      strip.setAttribute("data-open", "");
      panel.setAttribute("data-open", "");
    }
  }
  function leave() {
    clearTimeout(opening);
    clearTimeout(closing);
    closing = setTimeout(() => { if (!strip.matches(":focus-visible")) close(); }, 150);
  }
  listen(strip, "pointerenter", () => {
    clearTimeout(closing);
    if (!open) opening = setTimeout(show, 190);
  });
  listen(strip, "pointerleave", leave);
  listen(panel, "pointerenter", () => clearTimeout(closing));
  listen(panel, "pointerleave", leave);
  listen(strip, "focus", show);
  listen(strip, "blur", close);
  listen(window, "blur", close);
  listen(document, "keydown", e => { if (e.key === "Escape") close(); });
  listen(window, "scroll", position, true);
  listen(window, "resize", position);

  function fit(remeasure = false) {
    if (!strip.isConnected || !strip.clientWidth) return;
    if (!remeasure && strip.clientWidth === lastWidth) return;
    strip.removeAttribute("data-fit");
    if (remeasure) strip.style.setProperty("--cm-size", Math.ceil(line.getBoundingClientRect().width) + "px");
    for (const size of ["snug", "compact", "short", "quota", "mini"]) {
      if (line.scrollWidth <= strip.clientWidth) break;
      strip.dataset.fit = size;
    }
    lastWidth = strip.clientWidth;
    position();
  }
  const sizeObserver = new ResizeObserver(() => {
    if (strip.isConnected && !strip.getClientRects().length) schedule();
    else fit();
  });
  sizeObserver.observe(strip);

  function update(next) {
    current = next;
    const place = placement();
    if (!place) {
      close();
      strip.remove();
      lastData = null;
      return {ok: true, attached: false, visible: false};
    }
    if (strip.parentElement !== place.row || (place.before && strip.nextElementSibling !== place.before)) {
      close();
      place.row.insertBefore(strip, place.before || place.row.firstChild);
      lastData = null;
    }
    const root = document.documentElement;
    const dark = root.matches(".dark,[data-theme=dark]") ||
      (!root.matches(".light,[data-theme=light]") && darkScheme.matches);
    strip.toggleAttribute("data-dark", dark);
    panel.toggleAttribute("data-dark", dark);
    const zh = (root.lang || navigator.language).toLowerCase().startsWith("zh");
    const thread = currentThread(place);
    const data = next.thread && next.thread === thread ? next.metrics : {};
    const quota = ["fiveHour", "weekly"].map(name => {
      const q = next.quota?.[name];
      return q && (!q.resetsAt || q.resetsAt * 1000 > Date.now()) ? q : null;
    });
    const signature = JSON.stringify([data, quota, zh]);
    if (lastData !== signature) {
      lastData = signature;
      const labels = ["5h", zh ? "周" : "Week", "tok/s", "tok", zh ? "缓存" : "Cache", zh ? "上下文" : "Ctx"];
      const speed = Number.isFinite(data.tps) ? number.format(data.tps) : "—";
      const total = Number.isSafeInteger(data.total);
      const values = [percent(quota[0]?.remaining), percent(quota[1]?.remaining), speed,
        total ? compact.format(data.total) : "—", percent(data.cache), percent(data.context)];
      const descriptions = zh ? ["5 小时", "每周", "生成速度（本轮估算）", "累计 Token", "API 预估费用（USD）", "缓存命中率", "上下文占用"] :
        ["5 hours", "Weekly", "Est. speed this turn", "Total tokens", "Est. API cost (USD)", "Cache hit rate", "Context used"];
      if (lastLang !== zh) {
        put(heading, zh ? "剩余额度" : "Remaining quota");
        put(section, zh ? "当前对话" : "Current conversation");
        lastLang = zh;
      }
      fields.forEach((f, i) => {
        put(f.label, labels[i]);
        put(f.value, values[i]);
        if (f.ring) f.ring.style.setProperty("--p", bounded(data.context) + "%");
      });
      limits.forEach((q, i) => {
        const entry = quota[i];
        const low = Number.isFinite(entry?.remaining) && entry.remaining <= 20;
        q.node.toggleAttribute("data-low", low);
        fields[i].node.toggleAttribute("data-low", low);
        put(q.name, descriptions[i]);
        put(q.value, values[i]);
        q.progress.style.setProperty("--amount", bounded(entry?.remaining) / 100);
        const date = entry?.resetsAt && new Date(entry.resetsAt * 1000);
        const when = date && Number.isFinite(date.getTime()) ?
          date.toLocaleDateString(zh ? "zh-CN" : "en", {month:"short", day:"numeric"}) + " " + clock.format(date) : "";
        put(q.time, when ? (zh ? when + " 重置" : "Resets " + when) : (zh ? "重置时间未知" : "Reset unknown"));
      });
      const usd = data.cost?.usd;
      let cost = "—";
      if (Number.isFinite(usd) && usd >= 0) {
        cost = usd > 0 && usd < 0.01 ? "< $0.01" : dollars.format(usd);
        if (data.cost.partial) cost += zh ? "（部分）" : " (partial)";
      }
      const detail = [speed === "—" ? speed : speed + " tok/s", total ? number.format(data.total) : "—", cost, ...values.slice(4)];
      stats.forEach((s, i) => {
        put(s.label, descriptions[i + 2]);
        put(s.value, detail[i]);
      });
      strip.setAttribute("aria-label", heading.textContent + " " +
        descriptions.map((name, i) => name + " " + (i < 2 ? values[i] : detail[i - 2])).join(", "));
      fit(true);
    }
    const visible = strip.clientWidth > 0 && strip.clientHeight > 0 && getComputedStyle(strip).visibility === "visible";
    return {ok: true, attached: true, visible, clipped: visible && line.scrollWidth > strip.clientWidth + 1};
  }

  // Ignore chat streaming mutations. Re-evaluate only after a switch, removal
  // or a change inside the composer. The worker also checks every refresh.
  function schedule() {
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; update(current); });
  }
  const observer = new MutationObserver(records => {
    if (!strip.isConnected && lastData !== null) return schedule();
    if (records.some(r => r.type === "attributes" ||
      (!strip.isConnected && [...r.addedNodes].some(el => el.matches?.(composer + "," + trailing + "," + footer))) ||
      [...r.addedNodes, ...r.removedNodes].some(el => el.matches?.(portal + "," + portalThread)) ||
      (!strip.contains(r.target) && !panel.contains(r.target) && r.target.closest?.(trailing + "," + footer)))) schedule();
  });
  observer.observe(document.body, {childList: true, subtree: true, attributes: true,
    attributeFilter: ["data-app-action-sidebar-thread-active", "data-app-action-sidebar-thread-id",
      "aria-current", "data-above-composer-portal", "data-above-composer-conversation-id", "data-conversation-id", "hidden"]});
  observer.observe(document.documentElement, {attributes:true, attributeFilter:["class","lang","data-theme"]});
  listen(darkScheme, "change", schedule);
  window[key] = {version, state, update, observer, dispose() {
    close();
    events.abort();
    observer.disconnect();
    sizeObserver.disconnect();
    cancelAnimationFrame(frame);
    strip.remove();
    panel.remove();
    style.remove();
    delete window[key];
  }};
  return payload === null ? state() : update(payload);
})
