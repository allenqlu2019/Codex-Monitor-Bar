((payload) => {
  const id = "codex-monitor-composer-status";
  const key = "__codexMonitorComposerStatus";
  const version = 9;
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

  // A cached composer can still have a layout while hidden or slid off screen.
  // Resolve the portal against the outer root, even when controls are nested.
  function activeControls(selector, usable) {
    let first = null;
    for (const row of document.querySelectorAll(selector)) {
      const root = row.closest("[data-codex-composer-root]") || row.closest(composer);
      if (!root || row.closest('[hidden],[inert],[aria-hidden="true"]') ||
          getComputedStyle(row).visibility !== "visible" || !usable(row)) continue;
      const box = row.getClientRects().length ? row : root;
      if (box.getClientRects().length && box.checkVisibility?.({checkOpacity:true, checkVisibilityCSS:true}) === false) continue;
      const rect = box.getBoundingClientRect();
      if (rect.width && rect.height &&
          (rect.bottom <= 0 || rect.top >= innerHeight || rect.right <= 0 || rect.left >= innerWidth)) continue;
      const local = row.closest("[data-codex-composer]") || root;
      if (local.contains(document.activeElement)) return {root, row};
      first ??= {root, row};
    }
    return first;
  }

  function placement() {
    const place = activeControls(trailing, el => [...el.children].some(laidOut));
    if (place) {
      const {root, row:end} = place;
      const group = [...end.children].find(el => el.id !== id &&
        el.matches("div:not([role=button]), span:not([role=button])") && flex(el) && laidOut(el));
      if (group) return {root, row: group};
      if (flex(end)) return {root, row: end};
      if (flex(end.parentElement)) return {root, row: end.parentElement, before: end};
    }
    return activeControls(footer, el => laidOut(el) && flex(el));
  }

  const threadId = value => value?.match(/^(?:local:)?([\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})$/i)?.[1]?.toLowerCase() || null;
  function currentThread(place) {
    if (!place) return null;
    // Cached conversations can keep a hidden composer mounted. The portal belongs to this composer.
    const local = place.row.closest("[data-codex-composer]");
    const findPortal = root => root?.querySelector(portalThread) || root?.querySelector(portal);
    const marker = findPortal(local) || findPortal(place.root);
    const conversation = place.row.closest("[data-conversation-id]");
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
      --ink:#19233a;--secondary:#58657e;--blue:#3659c8;--track:#e7ecf5;--surface:#fff;
      --line:#dfe5ef;--inset:#f7f9fc;--tint:#4963b313;--warning:#af530c;
      --shade:#24395c24;--glass:#96a9cc;--water:#436bdb;--crest:#83b6ff;
      font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI",system-ui,sans-serif;
      font-variant-numeric:tabular-nums;box-sizing:border-box;direction:ltr;
      color:var(--ink);font-weight:500;letter-spacing:normal;white-space:nowrap;text-align:start;
    }
    #${id}[data-dark], #${panel.id}[data-dark] {
      --ink:#edf2ff;--secondary:#afbdd5;--blue:#91b1ff;--track:#37425b;--surface:#202634;
      --line:#394257;--inset:#262f40;--tint:#96baff1a;--warning:#ffb36b;
      --shade:#080d1a70;--glass:#617592;--water:#557de4;--crest:#99cdff;
    }
    #${id} {display:inline-flex;align-items:center;justify-content:center;flex:0 1 var(--cm-size,auto);
      min-width:0;max-width:100%;overflow:hidden;height:24px;line-height:16px;font-size:11.5px;
      margin-inline:3px;border-radius:7px;cursor:default;transition:background-color 160ms ease;}
    #${id}:is(:hover,:focus-visible,[data-open]) {background:var(--tint)}
    #${id}:focus-visible {outline:1.5px solid var(--blue);outline-offset:1px}
    #${id} .cm-line, #${id} .cm-item {display:inline-flex;align-items:center;flex:none}
    #${id} .cm-line {gap:8px;padding-inline:6px}
    #${id} .cm-item {gap:4px}
    #${id} .cm-item:is(.speed,.cache)::before {content:"";width:1px;height:10px;background:var(--line);margin-inline-end:5px}
    #${id} .cm-label {color:var(--secondary);font-size:11px}
    #${id} .cm-value, #${panel.id} .cm-value {font-weight:600}
    #${id} .cm-item:nth-child(-n+2) .cm-value, #${id} .speed svg {color:var(--blue)}
    #${id} .cm-item[data-low], #${panel.id} [data-low] {--blue:var(--warning)}
    #${id} .context[data-low] .cm-value {color:var(--warning)}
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
    #${id}:is([data-fit="short"],[data-fit="essential"],[data-fit="quota"],[data-fit="mini"]) .cm-line {font-size:11px}
    #${id}[data-fit="short"] :is(.speed,.tokens) .cm-label,
    #${id}[data-fit="essential"] :is(.tokens,.cache,.speed .cm-label), #${id}[data-fit="quota"] .cm-item:nth-child(n+3),
    #${id}[data-fit="mini"] .cm-item {display:none}
    #${id}[data-fit="mini"] .cm-mini {display:flex;color:var(--blue)}
    #${id}[data-fit="mini"] .cm-line {padding:0}
    #${id}[data-fit="mini"] svg {width:min(12px,var(--mini-width,12px))}
    #${panel.id} {
      position:fixed;z-index:1000;display:grid;grid-template-columns:86px minmax(0,1fr);gap:15px;
      width:min(440px,calc(100vw - 20px));max-height:min(calc(100vh - 20px),var(--available,100vh));
      padding:16px 17px 17px 14px;overflow:auto;overscroll-behavior:contain;scrollbar-width:thin;
      border-radius:16px;background:var(--surface);border:1px solid var(--line);
      box-shadow:0 12px 38px -8px var(--shade),0 2px 7px -2px var(--shade);
      font-size:12px;line-height:18px;visibility:hidden;pointer-events:none;opacity:0;
      transform:translateY(var(--offset,4px));transition:opacity 130ms ease,transform 160ms ease,visibility 0s 160ms}
    #${panel.id} *,#${panel.id} *::before,#${panel.id} *::after {box-sizing:border-box}
    #${panel.id}[data-open] {visibility:visible;pointer-events:auto;opacity:1;transform:translateY(0);
      transition:opacity 145ms ease,transform 185ms cubic-bezier(.2,.8,.2,1)}
    #${panel.id} [hidden] {display:none !important}
    #${panel.id} .cm-heading {font-size:13px;font-weight:650;line-height:19px}
    #${panel.id} .cm-detail {display:flex;align-items:center;gap:7px}
    #${panel.id} .cm-model {display:flex;align-items:center;min-width:0;gap:6px;margin-left:auto;
      font-size:11px;font-weight:550;color:var(--secondary)}
    #${panel.id} .cm-model::before {content:"";width:6px;height:6px;flex:none;border-radius:50%;background:var(--blue)}
    #${panel.id} .cm-model span {text-overflow:ellipsis;overflow:hidden;unicode-bidi:isolate}
    #${panel.id} .cm-summary {margin-top:5px;flex-wrap:wrap;gap:0 6px;color:var(--secondary)}
    #${panel.id} .cm-used {font-size:23px;font-weight:650;letter-spacing:-.65px;line-height:30px;color:var(--ink)}
    #${panel.id} [data-low] .cm-used {color:var(--warning)}
    #${panel.id} .cm-count {margin-left:auto;letter-spacing:.12px;font-weight:600;color:var(--ink)}
    #${panel.id} .cm-remainder {font-size:11.5px}
    #${panel.id} .cm-notice {color:var(--secondary);margin-top:7px;white-space:normal}
    #${panel.id} .cm-stats {display:grid;grid-template-columns:1fr 1.14fr .91fr;margin-top:12px;
      border-radius:10px;overflow:hidden;background:var(--inset);border:1px solid var(--line)}
    #${panel.id} .cm-stat {min-width:0;padding:7px 9px 8px}
    #${panel.id} .cm-stat+.cm-stat {border-left:1px solid var(--line)}
    #${panel.id} .cm-caption {font-size:11px;color:var(--secondary);gap:5px}
    #${panel.id} .cm-caption svg {width:12px;height:12px}
    #${panel.id} .cm-stat .cm-value {display:block;font-size:14px;line-height:20px;letter-spacing:-.15px;
      margin-top:2px;white-space:normal;overflow-wrap:anywhere}
    #${panel.id} .cm-unit {font-size:10.5px;letter-spacing:0;color:var(--secondary);font-weight:500}
    #${panel.id} .cm-cost {color:var(--secondary);margin-top:9px;gap:5px;flex-wrap:wrap}
    #${panel.id} .cm-cost .cm-value {margin-left:auto;color:var(--ink);white-space:normal;overflow-wrap:anywhere}
    #${panel.id} .cm-section {margin-top:12px;padding-top:11px;border-top:1px solid var(--line)}
    #${panel.id} .cm-quota {margin-top:9px}
    #${panel.id} .cm-quota .cm-detail {flex-wrap:wrap;row-gap:0}
    #${panel.id} .cm-reset {margin-left:auto;display:flex;align-items:center;gap:4px;font-size:11px;color:var(--secondary)}
    #${panel.id} .cm-reset svg {width:12px;height:12px}
    #${panel.id} .cm-quota .cm-value {color:var(--blue);font-size:12.5px}
    #${panel.id} .cm-track {height:5px;border-radius:4px;background:var(--track);margin-top:5px;overflow:hidden}
    #${panel.id} .cm-progress {display:block;width:100%;height:100%;background:var(--blue);border-radius:4px;
      transform-origin:left;transform:scaleX(var(--amount,0));transition:transform 240ms ease}

    /* The tube and its tick marks share a scale. The liquid moves inside a fixed glass outline. */
    #${panel.id} .cm-gauge {position:relative;border-right:1px solid var(--line)}
    #${panel.id} .cm-gauge-title {display:block;text-align:center;width:36px;font-size:10px;line-height:19px;
      color:var(--secondary);font-weight:650;letter-spacing:1px}
    #${panel.id} .cm-scale {position:absolute;top:33px;bottom:9px;width:100%;left:0}
    #${panel.id} .cm-tick {display:flex;position:absolute;align-items:center;gap:3px;left:39px;
      transform:translateY(-50%);font-size:10px;line-height:14px;color:var(--secondary)}
    #${panel.id} .cm-tick::before {content:"";height:1px;width:5px;background:var(--glass)}
    #${panel.id} .cm-tube {position:absolute;inset:-2px auto -2px 1px;width:34px;border:1px solid var(--glass);
      border-radius:17px;overflow:hidden;background:linear-gradient(90deg,var(--track),var(--inset) 31%,var(--surface) 64%,var(--track));
      box-shadow:inset 0 1px 4px var(--shade),0 1px 2px var(--shade)}
    #${panel.id} .cm-tube::after {content:"";position:absolute;inset:1px;border-radius:16px;
      background:linear-gradient(90deg,transparent 6%,#ffffff50 14%,#ffffff10 24%,transparent 60%,#203c7015 90%);
      border:1px solid #ffffff50}
    #${panel.id} .cm-liquid {position:absolute;inset:2px;border-radius:14px;overflow:hidden}
    #${panel.id} .cm-water {position:absolute;inset:0;transform:translateY(var(--empty,100%));
      background:linear-gradient(105deg,var(--water),#263f9f);transition:transform 320ms cubic-bezier(.25,.65,.3,1)}
    #${panel.id} .cm-water::before {content:"";display:block;border-radius:50%;margin-top:-3px;height:9px;
      background:var(--crest);border-bottom:1px solid #ffffffaa;box-shadow:0 2px 4px #324ab455}
    #${panel.id} .cm-water::after {content:"";display:block;width:2px;height:2px;border-radius:50%;margin:8px 0 0 10px;
      background:#ffffff90;box-shadow:9px 9px #ffffff55,3px 26px #ffffff80,-2px 18px #ffffff50}
    #${panel.id} [data-low].cm-gauge {--water:#e68a37;--crest:#ffc580}
    #${panel.id} [data-low] .cm-water {background:linear-gradient(105deg,var(--water),#a34915)}
    #${panel.id}[data-no-scale] {display:block;width:min(346px,calc(100vw - 20px));padding-left:17px}
    #${panel.id}[data-no-scale] .cm-gauge {display:none}
    @media (max-width:455px) {
      #${panel.id} {display:block;width:min(350px,calc(100vw - 20px));padding-left:17px}
      #${panel.id} .cm-gauge {display:none}
      #${panel.id} .cm-summary::after {content:"";flex-basis:100%;height:4px;border-radius:3px;margin-top:6px;
        background:linear-gradient(to right,var(--blue) var(--fill),var(--track) var(--fill))}
    }
    @media (max-width:338px) {
      #${panel.id},#${panel.id}[data-no-scale] {padding:12px}
      #${panel.id} .cm-stats {display:block;padding:4px 0}
      #${panel.id} .cm-stat {display:flex;justify-content:space-between;align-items:center;gap:4px;padding:2px 8px}
      #${panel.id} .cm-stat+.cm-stat {border:0}
      #${panel.id} .cm-stat .cm-value {font-size:12px;margin:0}
      #${panel.id} .cm-count {margin-left:0;flex-basis:100%}
    }
    @media (prefers-reduced-motion:reduce) {
      #${id},#${panel.id},#${panel.id}[data-open],#${panel.id} .cm-progress,#${panel.id} .cm-water {transition:none}
    }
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
  const gauge = make("div", panel, "cm-gauge");
  gauge.setAttribute("aria-hidden", "true");
  put(span(gauge, "cm-gauge-title"), "CTX");
  const scale = make("div", gauge, "cm-scale");
  const tube = make("div", scale, "cm-tube");
  const water = span(span(tube, "cm-liquid"), "cm-water");
  const ticks = [1, .75, .5, .25, 0].map(fraction => {
    const node = span(scale, "cm-tick");
    node.style.top = (1 - fraction) * 100 + "%";
    return {node, fraction};
  });

  const body = make("div", panel, "cm-body");
  const title = make("div", body, "cm-detail");
  const section = span(title, "cm-heading");
  const model = span(span(title, "cm-model"));
  const summary = make("div", body, "cm-detail cm-summary");
  const used = span(summary, "cm-used");
  const remainder = span(summary, "cm-remainder");
  const count = span(summary, "cm-count");
  const notice = make("div", body, "cm-notice");
  const grid = make("div", body, "cm-stats");
  const stats = ["speed", "tokens", "cache"].map(name => {
    const col = make("div", grid, "cm-stat");
    const caption = make("div", col, "cm-detail cm-caption");
    icon(caption, name);
    const value = span(col, "cm-value");
    const amount = span(value);
    return {label: span(caption), amount, unit: name === "speed" && span(value, "cm-unit")};
  });
  const costRow = make("div", body, "cm-detail cm-cost");
  icon(costRow, "cost");
  const costLabel = span(costRow);
  const costValue = span(costRow, "cm-value");
  const heading = make("div", body, "cm-heading cm-section");
  const limits = [0, 1].map(() => {
    const node = make("div", body, "cm-quota");
    const row = make("div", node, "cm-detail");
    const name = span(row);
    const value = span(row, "cm-value");
    const reset = span(row, "cm-reset");
    icon(reset, "clock");
    const time = span(reset);
    const progress = span(make("div", node, "cm-track"), "cm-progress");
    return {node, name, value, time, progress};
  });

  const number = new Intl.NumberFormat("en", {maximumFractionDigits: 1});
  const compact = new Intl.NumberFormat("en", {notation: "compact", maximumFractionDigits: 1});
  const dollars = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const clock = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit"});
  const percent = n => Number.isFinite(n) ? number.format(n) + "%" : "—";
  const validPercent = n => Number.isFinite(n) && n >= 0 && n <= 100;
  const validCount = n => Number.isSafeInteger(n) && n >= 0;
  const tickLabel = new Intl.NumberFormat("en", {notation:"compact", maximumSignificantDigits:3});
  const darkScheme = matchMedia("(prefers-color-scheme: dark)");
  const events = new AbortController();
  const listen = (target, name, fn, capture = false) =>
    target.addEventListener(name, fn, {capture, signal: events.signal});
  let opening, closing, frame, lastData, lastWidth, lastLine, current = {}, open = false;
  function position() {
    if (!open) return;
    const r = strip.getBoundingClientRect();
    if (!r.width || !r.height || r.bottom < 0 || r.top > innerHeight) return close();
    const above = r.top >= innerHeight - r.bottom;
    panel.style.setProperty("--available", Math.max(52, (above ? r.top : innerHeight - r.bottom) - 18) + "px");
    const w = panel.offsetWidth;
    const h = panel.offsetHeight;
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
    if (!open) panel.scrollTop = 0;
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
  listen(document, "keydown", e => {
    const focused = document.activeElement === strip;
    if (e.key === "Escape") {
      if (open && focused) { e.preventDefault(); e.stopPropagation(); }
      return close();
    }
    if (!open || !focused || panel.scrollHeight <= panel.clientHeight) return;
    const step = {ArrowUp:-32, ArrowDown:32, PageUp:-panel.clientHeight, PageDown:panel.clientHeight}[e.key];
    if (step) { e.preventDefault(); e.stopPropagation(); panel.scrollBy(0, step); }
  }, true);
  listen(document, "focusin", e => { if (e.target.closest?.(composer)) schedule(); });
  listen(window, "scroll", position, true);
  listen(window, "resize", position);

  function fit(remeasure = false) {
    if (!strip.isConnected) return;
    if (!remeasure && strip.clientWidth === lastWidth) return;
    strip.removeAttribute("data-fit");
    if (remeasure) strip.style.setProperty("--cm-size", Math.ceil(line.getBoundingClientRect().width) + "px");
    for (const size of ["snug", "compact", "short", "essential", "quota", "mini"]) {
      if (line.scrollWidth <= strip.clientWidth) break;
      strip.dataset.fit = size;
    }
    lastWidth = strip.clientWidth;
    if (strip.dataset.fit === "mini") strip.style.setProperty("--mini-width", lastWidth + "px");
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
      lastLine = lastData = null;
      return {ok: true, attached: false, visible: false};
    }
    if (strip.parentElement !== place.row || (place.before && strip.nextElementSibling !== place.before)) {
      close();
      // A host that clones its footer can also clone our inert markup.
      place.row.querySelector("#" + id)?.remove();
      place.row.insertBefore(strip, place.before || place.row.firstChild);
      lastLine = lastData = null;
    }
    if (!panel.isConnected) document.body.append(panel);
    if (!style.isConnected) document.head.append(style);
    const root = document.documentElement;
    const dark = root.matches(".dark,[data-theme=dark]") ||
      (!root.matches(".light,[data-theme=light]") && darkScheme.matches);
    strip.toggleAttribute("data-dark", dark);
    panel.toggleAttribute("data-dark", dark);
    const zh = (root.lang || navigator.language).toLowerCase().startsWith("zh");
    const thread = currentThread(place);
    const matches = thread && next.thread === thread;
    const data = (matches && next.metrics) || {};
    const session = !thread ? "no-thread" : matches ? next.sessionState : "switching";
    const quota = ["fiveHour", "weekly"].map(name => {
      const q = next.quota?.[name];
      return validPercent(q?.remaining) && (q.resetsAt == null || q.resetsAt * 1000 > Date.now()) ? q : null;
    });
    const signature = JSON.stringify([data, session, quota, zh]);
    if (lastData !== signature) {
      const context = validPercent(data.context) ? data.context : null;
      const limited = context >= 85;
      const speed = Number.isFinite(data.tps) && data.tps >= 0 ? number.format(data.tps) : "—";
      const total = validCount(data.total);
      const cache = validPercent(data.cache) ? percent(data.cache) : "—";
      const labels = ["5h", zh ? "周" : "Week", "tok/s", "tok", zh ? "缓存" : "Cache", zh ? "上下文" : "Ctx"];
      const values = [percent(quota[0]?.remaining), percent(quota[1]?.remaining), speed,
        total ? compact.format(data.total) : "—", cache, percent(context)];
      const descriptions = zh ? ["5 小时", "每周", "本轮估算速度", "累计 Token", "API 预估费用（USD）", "缓存命中率", "上下文占用"] :
        ["5 hours", "Weekly", "Est. speed this turn", "Total tokens", "Est. API cost (USD)", "Cache hit rate", "Context used"];
      fields.forEach((f, i) => {
        put(f.label, labels[i]);
        put(f.value, values[i]);
        if (f.ring) {
          f.ring.style.setProperty("--p", (context ?? 0) + "%");
          f.node.toggleAttribute("data-low", limited);
        }
      });

      const hasUsage = total || cache !== "—" || context !== null || speed !== "—" || validCount(data.contextUsedTokens);
      const modelName = typeof data.model === "string" ? data.model.slice(0, 128) : "";
      put(model, modelName);
      model.parentElement.hidden = !modelName;
      put(section, context !== null ? (zh ? "上下文窗口" : "Context window") : (zh ? "当前对话" : "Conversation"));
      panel.toggleAttribute("data-no-scale", context === null);
      summary.hidden = context === null;
      summary.toggleAttribute("data-low", limited);
      gauge.toggleAttribute("data-low", limited);
      const capacity = validCount(data.contextWindow) && data.contextWindow > 0 ? data.contextWindow : null;
      const usedTokens = validCount(data.contextUsedTokens) ? data.contextUsedTokens : null;
      const remaining = 100 - (context ?? 0);
      put(used, values[5]);
      put(remainder, zh ? "已用 · " + percent(remaining) + " 剩余" : "used · " + percent(remaining) + " left");
      put(count, usedTokens !== null && capacity ? compact.format(usedTokens) + " / " + compact.format(capacity) : "");
      summary.style.setProperty("--fill", (context ?? 0) + "%");
      water.style.setProperty("--empty", remaining + "%");
      for (const {node, fraction} of ticks) {
        put(node, capacity ? tickLabel.format(capacity * fraction) : percent(100 * fraction));
      }

      const messages = {
        "no-thread": zh ? "未识别到当前对话，进入 Codex 对话后将自动更新。" : "Open a Codex conversation to see usage.",
        "awaiting-log": zh ? "正在等待当前对话的本地日志。" : "Waiting for the local conversation log.",
        "unavailable": zh ? "暂时无法读取对话日志，正在重试。" : "Cannot read the conversation log. Retrying.",
        "switching": zh ? "正在读取当前对话的用量…" : "Loading conversation usage…"
      };
      const contextNote = usedTokens !== null && !capacity ?
        (zh ? "上下文已用 " : "Context used: ") + number.format(usedTokens) + " tok" : "";
      notice.hidden = hasUsage && !contextNote;
      put(notice, hasUsage ? contextNote : messages[session] || (zh ? "正在等待首次用量记录。" : "Waiting for the first usage record."));
      grid.hidden = costRow.hidden = !hasUsage;
      const captions = zh ? ["本轮速度", "累计 Token", "缓存命中"] : ["Est. speed", "Total tokens", "Cache hit"];
      const amounts = [speed, total ? number.format(data.total) : "—", cache];
      stats.forEach((s, i) => {
        put(s.label, captions[i]);
        put(s.amount, amounts[i]);
        if (s.unit) put(s.unit, speed === "—" ? "" : " tok/s");
      });
      const usd = data.cost?.usd;
      let cost = "—";
      if (Number.isFinite(usd) && usd >= 0) {
        cost = usd > 0 && usd < 0.01 ? "< $0.01" : dollars.format(usd);
        if (data.cost.partial) cost += zh ? "（部分）" : " (partial)";
      }
      put(costLabel, descriptions[4]);
      put(costValue, cost);
      put(heading, zh ? "剩余额度" : "Remaining quota");
      limits.forEach((q, i) => {
        const entry = quota[i];
        const low = entry?.remaining <= 20;
        q.node.toggleAttribute("data-low", low);
        fields[i].node.toggleAttribute("data-low", low);
        put(q.name, descriptions[i]);
        put(q.value, values[i]);
        q.progress.style.setProperty("--amount", (entry?.remaining ?? 0) / 100);
        const date = entry?.resetsAt && new Date(entry.resetsAt * 1000);
        const when = date && Number.isFinite(date.getTime()) ?
          date.toLocaleDateString(zh ? "zh-CN" : "en", {month:"short", day:"numeric"}) + " " + clock.format(date) : "";
        put(q.time, when ? (zh ? when + " 重置" : "Resets " + when) : (zh ? "重置时间未知" : "Reset unknown"));
      });
      const detail = [speed === "—" ? speed : speed + " tok/s", amounts[1], cost, cache, values[5]];
      strip.setAttribute("aria-label", heading.textContent + " " +
        descriptions.map((name, i) => name + " " + (i < 2 ? values[i] : detail[i - 2])).join(", "));
      // A new exact token count or cost often leaves the compact line unchanged.
      const lineKey = JSON.stringify([zh, values]);
      if (lastLine !== lineKey) fit(true);
      else position();
      lastData = signature;
      lastLine = lineKey;
    } else if (open) position();  // Host layout changes may move an unchanged composer.
    const visible = strip.clientWidth > 0 && strip.clientHeight > 0 && getComputedStyle(strip).visibility === "visible";
    return {ok: true, attached: true, visible, clipped: visible && line.scrollWidth > strip.clientWidth + 1};
  }

  // Ignore chat streaming mutations. Re-evaluate only after a switch, removal
  // or a change inside the composer. The worker also checks every refresh.
  function schedule() {
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; update(current); });
  }
  const observer = new MutationObserver(records => {
    if ((!strip.isConnected || !panel.isConnected) && lastData !== null) return schedule();
    if (records.some(r => {
      if (strip.contains(r.target) || panel.contains(r.target)) return false;
      if (r.type === "attributes" || r.target.closest?.(trailing + "," + footer)) return true;
      const targets = strip.isConnected ? portal + "," + portalThread :
        composer + "," + trailing + "," + footer;
      return [...r.addedNodes, ...r.removedNodes].some(el => el.matches?.(targets) ||
        ((!strip.isConnected || r.target.closest?.(composer)) && el.querySelector?.(targets)));
    })) schedule();
  });
  observer.observe(document.body, {childList: true, subtree: true, attributes: true,
    attributeFilter: ["data-app-action-sidebar-thread-active", "data-app-action-sidebar-thread-id",
      "aria-current", "data-above-composer-portal", "data-above-composer-conversation-id", "data-conversation-id",
      "hidden", "inert", "aria-hidden"]});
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
