// Injected by qa_framework.ui.recorder. Requires candidates.js and the __qaRecord binding.
(() => {
  if (window.__qaRecorderInstalled || window.top !== window) return;
  window.__qaRecorderInstalled = true;

  const cfg = window.__QA_CONFIG || {};
  const HOST_ID = "__qa_toolbar_host";
  let mode = "record"; // record | assert_visible | assert_text | assert_value | screenshot_element
  let pendingFill = null;
  let lastEnter = null;

  const send = (event) => {
    try { window.__qaRecord({ ...event, url: location.href, ts: Date.now() }); } catch (e) { /* page unloading */ }
  };
  const ours = (el) => el && el.closest && el.closest(`#${HOST_ID}`);
  const isTextInput = (el) => {
    if (!el || !el.tagName) return false;
    const tag = el.tagName.toLowerCase();
    if (tag === "textarea") return true;
    if (tag !== "input") return el.isContentEditable;
    const type = (el.getAttribute("type") || "text").toLowerCase();
    return !["checkbox", "radio", "button", "submit", "reset", "file", "image", "range", "color"].includes(type);
  };
  const isSecret = (el) => (el.getAttribute("type") || "").toLowerCase() === "password";

  // Clicks on labels/spans inside buttons/links record the interactive ancestor.
  const interactive = (el) =>
    el.closest("button, a[href], input, select, textarea, [role=button], [role=link], [role=menuitem], [role=tab], [role=checkbox], [role=option], label, summary") || el;

  function flushFill() {
    if (!pendingFill) return;
    const { el } = pendingFill;
    pendingFill = null;
    const target = window.__qa.describe(el, cfg);
    if (isSecret(el)) send({ action: "fill", target, secret: true });
    else send({ action: "fill", target, value: el.isContentEditable ? el.innerText : el.value });
  }

  // ---------------------------------------------------------------- capture
  document.addEventListener("input", (e) => {
    if (ours(e.target) || !isTextInput(e.target)) return;
    if (pendingFill && pendingFill.el !== e.target) flushFill();
    pendingFill = { el: e.target };
  }, true);
  document.addEventListener("change", (e) => {
    const el = e.target;
    if (ours(el)) return;
    if (isTextInput(el)) { flushFill(); return; }
    if (el.tagName && el.tagName.toLowerCase() === "select") {
      flushFill();
      const values = Array.from(el.selectedOptions).map((o) => o.value);
      send({ action: "select", target: window.__qa.describe(el, cfg), value: el.multiple ? values : values[0] });
    }
  }, true);
  document.addEventListener("focusout", (e) => { if (!ours(e.target)) flushFill(); }, true);
  document.addEventListener("keydown", (e) => {
    if (ours(e.target) || mode !== "record") return;
    if (["Enter", "Tab", "Escape"].includes(e.key) && (isTextInput(e.target) || e.key === "Escape")) {
      flushFill();
      send({ action: "press", target: window.__qa.describe(e.target, cfg), value: e.key });
      if (e.key === "Enter") lastEnter = { form: e.target.form, at: performance.now() };
    }
  }, true);

  document.addEventListener("click", (e) => {
    if (ours(e.target)) return;
    const el = interactive(e.target);
    if (mode !== "record") {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      recordAssertion(el);
      return;
    }
    if (isTextInput(el)) return; // focusing a field is implied by the fill
    // Enter in a field makes the browser click the submit button; the press already covers it.
    const implicit = lastEnter && e.detail === 0 && el.form && el.form === lastEnter.form
      && performance.now() - lastEnter.at < 1000;
    lastEnter = null;
    if (implicit) return;
    flushFill();
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    if (tag === "select" || (tag === "label" && el.control && isTextInput(el.control))) return;
    if (tag === "input" && (type === "checkbox" || type === "radio")) {
      send({ action: el.checked ? "check" : "uncheck", target: window.__qa.describe(el, cfg) });
      return;
    }
    send({ action: "click", target: window.__qa.describe(el, cfg) });
  }, true);

  // The two preceding clicks are collapsed into this step on the Python side.
  document.addEventListener("dblclick", (e) => {
    if (ours(e.target) || mode !== "record") return;
    send({ action: "dblclick", target: window.__qa.describe(interactive(e.target), cfg) });
  }, true);

  // ---------------------------------------------------------------- assertions
  function recordAssertion(el) {
    const target = window.__qa.describe(el, cfg);
    if (mode === "hover") send({ action: "hover", target });
    else if (mode === "assert_visible") send({ action: "assert_visible", target });
    else if (mode === "assert_text") send({ action: "assert_text", target, value: (el.innerText || el.textContent || "").trim().slice(0, 200) });
    else if (mode === "assert_value") {
      if (isSecret(el)) send({ action: "assert_value", target, secret: true });
      else send({ action: "assert_value", target, value: el.value !== undefined ? el.value : "" });
    }
    else if (mode === "assert_enabled") send({ action: "assert_enabled", target });
    else if (mode === "assert_snapshot") send({ action: "assert_snapshot", target });
    setMode("record");
  }

  let hovered = null;
  document.addEventListener("mouseover", (e) => {
    if (mode === "record" || ours(e.target)) return;
    if (hovered) hovered.style.outline = hovered.__qaOutline || "";
    hovered = interactive(e.target);
    hovered.__qaOutline = hovered.style.outline;
    hovered.style.outline = "2px solid #f59e0b";
  }, true);

  // ---------------------------------------------------------------- toolbar
  const MODES = [
    ["record", "● Record", "Recording clicks and typing"],
    ["hover", "Hover", "Click an element to record a hover"],
    ["assert_visible", "Visible", "Click an element: assert it is visible"],
    ["assert_text", "Text", "Click an element: assert its text"],
    ["assert_value", "Value", "Click a field: assert its value"],
    ["assert_enabled", "Enabled", "Click an element: assert it is enabled"],
    ["assert_snapshot", "ARIA snapshot", "Click an element: assert its accessibility snapshot"],
  ];
  let buttons = {};
  let statusEl = null;
  let visualCount = 0;

  function setMode(next) {
    mode = next;
    if (hovered) { hovered.style.outline = hovered.__qaOutline || ""; hovered = null; }
    Object.entries(buttons).forEach(([key, b]) => b.classList.toggle("on", key === mode));
    if (statusEl) statusEl.textContent = MODES.find((m) => m[0] === mode)[2];
    document.documentElement.style.cursor = mode === "record" ? "" : "crosshair";
  }

  function buildToolbar() {
    if (document.getElementById(HOST_ID) || !document.body) return;
    const host = document.createElement("div");
    host.id = HOST_ID;
    host.style.cssText = "position:fixed;z-index:2147483647;bottom:16px;right:16px;";
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `
      <style>
        .bar{font:12px/1.4 Segoe UI,system-ui,sans-serif;background:#0f172a;color:#e2e8f0;border:1px solid #334155;
             border-radius:10px;padding:8px;box-shadow:0 8px 24px rgba(0,0,0,.35);display:flex;flex-direction:column;gap:6px;min-width:300px}
        .title{font-weight:600;display:flex;justify-content:space-between;align-items:center}
        .row{display:flex;gap:4px;flex-wrap:wrap}
        button{font:inherit;border:1px solid #334155;background:#1e293b;color:#e2e8f0;border-radius:6px;padding:4px 8px;cursor:pointer}
        button.on{background:#2563eb;border-color:#2563eb;color:#fff}
        .status{color:#94a3b8}
        .dot{width:8px;height:8px;border-radius:50%;background:#ef4444;display:inline-block;margin-right:6px;animation:p 1.2s infinite}
        @keyframes p{50%{opacity:.3}}
      </style>
      <div class="bar">
        <div class="title"><span><span class="dot"></span>QA Recorder</span><span class="status"></span></div>
        <div class="row modes"></div>
        <div class="row">
          <button data-act="assert_url">Assert URL</button>
          <button data-act="assert_title">Assert title</button>
          <button data-act="assert_visual" title="Visual regression check of this page">Visual check</button>
        </div>
      </div>`;
    const modesRow = root.querySelector(".modes");
    statusEl = root.querySelector(".status");
    buttons = {};
    for (const [key, label, hint] of MODES) {
      const b = document.createElement("button");
      b.textContent = label;
      b.title = hint;
      b.addEventListener("click", (e) => { e.stopPropagation(); setMode(key); });
      modesRow.appendChild(b);
      buttons[key] = b;
    }
    root.querySelector('[data-act="assert_url"]').addEventListener("click", (e) => {
      e.stopPropagation(); send({ action: "assert_url", value: location.href });
    });
    root.querySelector('[data-act="assert_title"]').addEventListener("click", (e) => {
      e.stopPropagation(); send({ action: "assert_title", value: document.title });
    });
    root.querySelector('[data-act="assert_visual"]').addEventListener("click", (e) => {
      e.stopPropagation();
      visualCount += 1;
      const base = (document.title || location.pathname).toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 50) || "page";
      send({ action: "assert_visual", value: `${base}_${visualCount}` });
    });
    document.body.appendChild(host);
    setMode("record");
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", buildToolbar);
  else buildToolbar();
  window.addEventListener("beforeunload", flushFill);
})();
