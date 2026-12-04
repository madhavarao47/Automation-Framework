// UI Studio client. Every control calls a real backend operation (see portal/studio_api.py).
(() => {
  "use strict";
  const root = document.getElementById("studio");
  if (!root) return;
  const project = root.dataset.project;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const ACTION_TYPES = {
    goto: "Navigate", click: "Click", dblclick: "Double-click", hover: "Hover", fill: "Fill", press: "Press key",
    check: "Check", uncheck: "Uncheck", select: "Select option", wait_for_url: "Wait for URL",
    assert_visible: "Assert visible", assert_hidden: "Assert hidden", assert_text: "Assert text",
    assert_value: "Assert value", assert_enabled: "Assert enabled", assert_count: "Assert count",
    assert_snapshot: "Assert ARIA snapshot", assert_url: "Assert URL", assert_title: "Assert title",
    assert_visual: "Visual check",
  };
  const PAGE_ACTIONS = new Set(["goto", "wait_for_url", "assert_url", "assert_title", "assert_visual"]);
  const NO_VALUE = new Set(["click", "dblclick", "hover", "check", "uncheck", "assert_visible", "assert_hidden", "assert_enabled"]);

  const S = {
    config: null, recordings: [], current: null, dirty: false, code: null, pomFiles: [],
    recordRun: null, playRun: null, stepStatus: {}, inspection: {}, playEvents: [], summary: null,
    configFiles: null, playbacks: [], editIndex: null, editInsert: null, review: [],
    dbgRun: null, dbgEvents: [], breakpoints: new Set(),
  };

  // ---------------------------------------------------------------- api helpers
  async function api(path, options = {}) {
    const response = await fetch(`/api/p/${encodeURIComponent(project)}/ui${path}`, {
      headers: { "Content-Type": "application/json" }, ...options,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `${response.status} ${response.statusText}`);
    return data;
  }
  const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

  function flash(message, kind = "info") {
    const el = $("flash");
    el.className = `alert ${kind}`;
    el.textContent = message;
    el.hidden = false;
    clearTimeout(flash.timer);
    flash.timer = setTimeout(() => { el.hidden = true; }, kind === "error" ? 9000 : 4500);
  }
  const guard = (fn) => async (...args) => {
    try { await fn(...args); } catch (e) { flash(e.message, "error"); }
  };

  function setStatus(kind, text) {
    $("status-dot").className = `dot ${kind}`;
    $("status-text").textContent = text;
  }

  const opts = () => ({
    comments: $("opt-comments").checked, pretty: $("opt-pretty").checked, pom: $("opt-pom").checked,
    browser: $("cfg-browser").value, headless: $("opt-headless").checked, environment: $("cfg-env").value,
    speed: $("cfg-speed").value, screenshots: $("opt-screens").checked,
    healing: $("opt-healing").checked, healing_code: $("opt-healing-code").checked,
  });
  const codeQuery = () => {
    const o = opts();
    return `comments=${o.comments ? 1 : 0}&pretty=${o.pretty ? 1 : 0}&healing_code=${o.healing_code ? 1 : 0}`;
  };

  // ---------------------------------------------------------------- syntax highlight (python)
  function highlight(code) {
    const re = /(#[^\n]*)|("""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|\b(def|class|import|from|return|if|else|elif|for|in|not|and|or|None|True|False|with|as|pass|raise|try|except|lambda|self)\b|\b(\d+(?:\.\d+)?)\b|\b([A-Za-z_]\w*)(?=\()/g;
    let out = "", last = 0, m;
    while ((m = re.exec(code))) {
      out += esc(code.slice(last, m.index));
      const cls = m[1] ? "tok-c" : m[2] ? "tok-s" : m[3] ? "tok-k" : m[4] ? "tok-n" : "tok-f";
      out += `<span class="${cls}">${esc(m[0])}</span>`;
      last = re.lastIndex;
    }
    return out + esc(code.slice(last));
  }

  // ---------------------------------------------------------------- locator display
  function locatorText(c) {
    if (!c) return "";
    return baseLocatorText(c) + (c.nth != null ? `.nth(${c.nth})` : "");
  }
  function baseLocatorText(c) {
    const q = (s) => JSON.stringify(s);
    switch (c.strategy) {
      case "testid": return `get_by_test_id(${q(c.value)})`;
      case "role": return `get_by_role(${q(c.value)}${c.name ? `, name=${q(c.name)}` : ""})`;
      case "label": return `get_by_label(${q(c.value)})`;
      case "placeholder": return `get_by_placeholder(${q(c.value)})`;
      case "text": return `get_by_text(${q(c.value)})`;
      case "xpath": return `locator("xpath=${c.value}")`;
      default: return `locator(${q(c.value)})`;
    }
  }
  function valueText(a) {
    if (a.secret) return `<span class="badge secret">\${${esc(a.secret)}}</span>`;
    if (a.type === "goto" || a.type === "wait_for_url") return `<code>${esc(a.url || a.value || "")}</code>`;
    if (a.type === "assert_snapshot") return `<code title="${esc(a.value || "")}">${esc((a.value || "").split("\n")[0])}…</code>`;
    if (Array.isArray(a.value)) return esc(a.value.join(", "));
    return esc(a.value ?? "");
  }

  // ---------------------------------------------------------------- rendering
  function render() {
    const rec = S.current;
    const recording = !!(S.recordRun && S.recordRun.status === "running");
    const playing = !!(S.playRun && S.playRun.status === "running");
    const debugging = !!(S.dbgRun && S.dbgRun.status === "running");
    const saved = !!(rec && S.recordings.some((r) => r.name === rec.name));
    $("ws-title").textContent = rec ? `${rec.name} · ${rec.actions.length} actions${S.dirty ? " · unsaved" : ""}` : "";
    $("btn-record").disabled = recording || playing || debugging;
    $("btn-stop").disabled = !recording;
    $("btn-play").disabled = !saved || recording || playing || debugging;
    for (const id of ["btn-generate", "btn-pom", "btn-download", "btn-export", "btn-delete"]) $(id).disabled = !saved || recording;
    $("btn-copy").disabled = !S.code;
    $("btn-add-action").disabled = $("btn-add-assert").disabled = !rec || recording;
    $("btn-save").disabled = !S.dirty || recording;
    $("btn-run-test").disabled = !(rec && S.recordings.find((r) => r.name === rec.name)?.has_test);
    $("btn-run-pom").disabled = !(rec && S.recordings.find((r) => r.name === rec.name)?.has_pom);
    renderActions(recording);
    renderReview(recording);
    renderCode();
    renderSummary();
    renderTimeline();
    renderHealing();
    renderDebugger(saved && !recording && !playing);
  }

  // ---------------------------------------------------------------- debugger
  const bpKey = () => `qa-bp:${project}:${S.current?.name || ""}`;
  function loadBreakpoints() {
    try { S.breakpoints = new Set(JSON.parse(localStorage.getItem(bpKey()) || "[]")); } catch { S.breakpoints = new Set(); }
  }
  function saveBreakpoints() { localStorage.setItem(bpKey(), JSON.stringify([...S.breakpoints])); }
  function dbgState() {
    return [...S.dbgEvents].reverse().find((e) => e.event === "debug_state") || null;
  }
  function renderDebugger(canStart) {
    const rec = S.current;
    const live = !!(S.dbgRun && S.dbgRun.status === "running");
    const st = dbgState();
    const status = live ? (st?.status || "starting") : (st ? "stopped" : "idle");
    const waiting = ["paused", "failed"].includes(status);
    $("dbg-start").disabled = live || !canStart || S.dirty;
    $("dbg-step").disabled = $("dbg-continue").disabled = $("dbg-skip").disabled = !(live && waiting);
    $("dbg-pause").disabled = !(live && status === "running");
    $("dbg-stop").disabled = !live;
    $("dbg-status").textContent = status;
    $("dbg-status").className = "";
    $("dbg-next").textContent = st && st.next_step <= st.total ? `${st.next_step} / ${st.total}` : st ? "end" : "—";
    $("dbg-counts").textContent = st?.counts ? `${st.counts.passed + st.counts.healed} ok · ${st.counts.failed} failed · ${st.counts.skipped} skipped` : "—";
    $("dbg-url").textContent = st?.url || "—";
    const err = st?.last_error;
    $("dbg-error").hidden = !err;
    if (err) $("dbg-error").innerHTML = `<strong>Step ${esc(err.step ?? "")} · ${esc((err.category || "").replace(/_/g, " "))}:</strong> ${esc(err.message)}<br><small>Fix the page or locator, then Step to retry or Skip to move on.</small>`;
    if (st?.screenshot && S.dbgRun) {
      $("dbg-shot").src = `/api/p/${encodeURIComponent(project)}/ui/runs/${S.dbgRun.run_id}/steps/${parseInt(st.screenshot.match(/(\d+)\.png/)[1], 10)}.png?t=${encodeURIComponent(st.ts)}`;
      $("dbg-shot").hidden = false;
      $("dbg-shot-caption").textContent = `After step ${parseInt(st.screenshot.match(/(\d+)\.png/)[1], 10)} · ${st.reason || ""}`;
    } else if (!live) {
      $("dbg-shot").hidden = true;
    }
    const statusOf = {};
    for (const e of S.dbgEvents) {
      if (e.event === "step_started") statusOf[e.step] = "playing";
      if (e.event === "step_passed") statusOf[e.step] = e.healed ? "healed" : "passed";
      if (e.event === "step_failed") statusOf[e.step] = "failed";
      if (e.event === "step_skipped") statusOf[e.step] = "skipped";
    }
    $("dbg-actions").innerHTML = rec && rec.actions.length ? rec.actions.map((a, i) => {
      const step = i + 1;
      const isNext = live && st && st.next_step === step && waiting;
      const bp = S.breakpoints.has(step);
      return `<tr class="${a.enabled === false ? "disabled" : ""} ${isNext ? "current" : ""}">
        <td><button class="sm" data-bp="${step}" title="Toggle breakpoint" style="color:${bp ? "var(--danger)" : "var(--muted)"};border-color:${bp ? "var(--danger)" : "var(--border)"}">${bp ? "&#9679;" : "&#9675;"}</button></td>
        <td>${isNext ? "&#9654; " : ""}${step}</td>
        <td><strong>${esc(ACTION_TYPES[a.type] || a.type)}</strong> <small class="muted">${esc(a.target?.name || a.url || a.value || "")}</small></td>
        <td><span class="status ${esc(statusOf[step] || "pending")}">${esc(statusOf[step] || (isNext ? "next" : "pending"))}</span></td></tr>`;
    }).join("") : `<tr><td colspan="4" class="muted">Open a saved recording to debug it.</td></tr>`;
  }

  async function pollDebug() {
    if (!S.dbgRun) return;
    let data;
    try { data = await api(`/runs/${S.dbgRun.run_id}`); } catch (e) { flash(e.message, "error"); return; }
    S.dbgRun = data.run;
    S.dbgEvents = data.events;
    const st = dbgState();
    if (data.run.status === "running") {
      const label = { paused: `Debugging · paused before step ${st?.next_step}`, running: "Debugging · running…",
        failed: `Debugging · step ${st?.last_error?.step} failed`, finished: "Debugging · reached the end" }[st?.status] || "Debugging · starting browser…";
      setStatus(st?.status === "failed" ? "failed" : "playing", label);
      render();
      setTimeout(pollDebug, 700);
      return;
    }
    setStatus("stopped", "Debug session ended");
    render();
  }

  async function debugCommand(command, extra = {}) {
    await post(`/debug/${S.dbgRun.run_id}/command`, { command, ...extra });
  }

  function renderHealing() {
    const heals = S.playEvents.filter((e) => e.event === "healed");
    $("heal-count").hidden = !heals.length;
    $("heal-count").textContent = heals.length;
    $("heal-body").innerHTML = heals.length ? heals.map((e) => {
      const h = e.heal;
      const used = h.strategy === "fallback" ? h.healed_with.expression
        : `${(h.new_candidates[0] && locatorText(h.new_candidates[0])) || h.healed_with.expression} (score ${h.score})`;
      return `<tr><td>${e.step}</td><td>${esc(h.target)}</td>
        <td><code>${esc((h.original.expression || "").replace(/^page\./, ""))}</code></td>
        <td><code>${esc(used.replace(/^page\./, ""))}</code></td>
        <td><span class="status healed">${esc(h.strategy)}</span></td>
        <td class="actions"><button class="sm primary" data-accept="${e.step}">Accept fix</button></td></tr>`;
    }).join("") : `<tr><td colspan="6" class="muted">No steps needed healing in the latest playback.</td></tr>`;
  }

  function renderActions(readOnly) {
    const body = $("actions-body");
    const rec = S.current;
    if (!rec || !rec.actions.length) {
      body.innerHTML = `<tr><td colspan="6" class="muted">${readOnly ? "Waiting for your first action in the browser…" : "No actions yet."}</td></tr>`;
      $("actions-hint").textContent = readOnly ? "Recording: actions appear here in real time." : "Start a recording or open a saved one.";
      return;
    }
    $("actions-hint").textContent = readOnly ? "Recording: actions appear here in real time (editing unlocks when you stop)."
      : "Edit, reorder, duplicate, disable or delete steps, then Save changes.";
    const running = S.playEvents.length && S.playRun && S.playRun.status === "running";
    body.innerHTML = rec.actions.map((a, i) => {
      const step = i + 1;
      const st = S.stepStatus[step] || (readOnly ? "recorded" : a.enabled === false ? "skipped" : "pending");
      const target = a.target;
      const primary = target ? target.candidates[0] : null;
      const alts = target ? target.candidates.length - 1 : 0;
      const insp = S.inspection[step];
      const inspList = insp ? `<ul class="candidates">${insp.map((c) =>
        `<li><span class="badge">${esc(c.strategy)}</span><code>${esc(c.expression.replace(/^page\./, ""))}</code>
         <span class="badge" title="matches">${c.count}×</span>${c.visible ? '<span class="badge">visible</span>' : ""}${c.unique ? "" : '<span class="badge secret">not unique</span>'}</li>`).join("")}</ul>` : "";
      const locator = target
        ? `<div><span class="badge">${esc(primary.strategy)}</span> <code>${esc(locatorText(primary))}</code>${alts ? ` <span class="badge" title="${esc(target.candidates.slice(1).map(locatorText).join("\n"))}">+${alts} alt</span>` : ""}</div>
           <small class="muted">${esc(target.name)}</small>${inspList}`
        : `<span class="muted">page</span>`;
      const disabledBtn = readOnly ? "disabled" : "";
      const cls = `${a.enabled === false ? "disabled" : ""} ${running && st === "playing" ? "current" : ""}`;
      return `<tr class="${cls}">
        <td>${step}</td>
        <td><strong>${esc(ACTION_TYPES[a.type] || a.type)}</strong>${a.note ? `<br><small class="muted">${esc(a.note)}</small>` : ""}</td>
        <td>${locator}</td>
        <td>${valueText(a)}</td>
        <td><span class="status ${esc(st)}">${esc(st)}</span></td>
        <td class="actions">
          <button class="sm" data-op="up" data-i="${i}" ${disabledBtn || (i === 0 ? "disabled" : "")} title="Move up">&#8593;</button>
          <button class="sm" data-op="down" data-i="${i}" ${disabledBtn || (i === rec.actions.length - 1 ? "disabled" : "")} title="Move down">&#8595;</button>
          <button class="sm" data-op="dup" data-i="${i}" ${disabledBtn} title="Duplicate">&#10697;</button>
          <button class="sm" data-op="edit" data-i="${i}" ${disabledBtn} title="Edit">&#9998;</button>
          <button class="sm" data-op="assert" data-i="${i}" ${disabledBtn} title="Insert assertion after">+A</button>
          <button class="sm" data-op="toggle" data-i="${i}" ${disabledBtn} title="${a.enabled === false ? "Enable" : "Disable"}">&#9211;</button>
          <button class="sm danger" data-op="del" data-i="${i}" ${disabledBtn} title="Delete">&#10005;</button>
        </td></tr>`;
    }).join("");
  }

  function renderReview(recording) {
    const items = !recording && !S.dirty ? (S.review || []) : [];
    $("review").hidden = !items.length;
    const warnings = items.filter((f) => f.severity === "warning").length;
    $("review-count").textContent = `${warnings} warning(s), ${items.length - warnings} note(s)`;
    $("review-list").innerHTML = items.map((f) =>
      `<li><span class="badge ${f.severity === "warning" ? "secret" : ""}">${esc(f.kind.replace(/_/g, " "))}</span> ${f.step ? `Step ${f.step}: ` : ""}${esc(f.message)}</li>`).join("");
  }

  function renderCode() {
    const code = S.code;
    if (!code) {
      $("code-view").textContent = "Generated code appears here.";
      $("code-path").textContent = "";
      $("code-valid").textContent = "";
      return;
    }
    $("code-view").innerHTML = highlight(code.test.content);
    $("code-path").textContent = code.test.path;
    $("code-valid").textContent = code.test.error ? `Syntax error: ${code.test.error}` : "Valid Python";
    const select = $("pom-file");
    const previous = select.value;
    select.innerHTML = (code.pom || []).map((f) => `<option>${esc(f.path)}</option>`).join("");
    if ((code.pom || []).some((f) => f.path === previous)) select.value = previous;
    else {
      const firstPage = (code.pom || []).find((f) => /_page\.py$/.test(f.path));
      if (firstPage) select.value = firstPage.path;
    }
    renderPom();
  }
  function renderPom() {
    const file = (S.code?.pom || []).find((f) => f.path === $("pom-file").value);
    $("pom-view").innerHTML = file ? (file.path.endsWith(".py") ? highlight(file.content) : esc(file.content)) : "Convert a recording to see its page objects.";
  }

  function renderSummary() {
    const s = S.summary;
    const box = $("summary");
    const live = S.playRun && S.playRun.status === "running";
    if (!s && !live) { box.hidden = true; $("failure").hidden = true; return; }
    const passed = Object.values(S.stepStatus).filter((x) => x === "passed").length;
    const healedCount = Object.values(S.stepStatus).filter((x) => x === "healed").length;
    const failed = Object.values(S.stepStatus).filter((x) => x === "failed").length;
    const skipped = Object.values(S.stepStatus).filter((x) => x === "skipped").length;
    const current = Object.entries(S.stepStatus).find(([, v]) => v === "playing");
    const total = s ? s.total : (S.current ? S.current.actions.length : 0);
    box.innerHTML = [
      ["Total steps", total], ["Passed", s ? s.passed : passed], ["Healed", s ? (s.healed || 0) : healedCount],
      ["Failed", s ? s.failed : failed], ["Skipped", s ? s.skipped : skipped],
      ["Duration", s ? `${(s.duration_ms / 1000).toFixed(1)} s` : "…"],
      ["Current step", current ? current[0] : (s ? "done" : "—")],
    ].map(([k, v]) => `<div><span class="muted">${k}</span><b>${esc(v)}</b></div>`).join("");
    box.hidden = false;
    const failure = s ? s.failure : (S.playEvents.find((e) => e.event === "step_failed") || {}).error;
    if (failure) {
      $("failure").innerHTML = `<strong>Step ${esc(failure.step ?? "")} failed (${esc((failure.category || "").replace(/_/g, " "))}):</strong> ${esc(failure.message)}`;
      $("failure").hidden = false;
    } else $("failure").hidden = true;
  }

  function renderTimeline() {
    const shots = S.playEvents.filter((e) => e.screenshot && S.playRun);
    const visuals = Object.fromEntries(S.playEvents.filter((e) => e.event === "visual").map((e) => [e.step, e.visual]));
    const base = `/api/p/${esc(project)}/ui/runs/${esc(S.playRun?.run_id || "")}`;
    $("timeline").innerHTML = shots.length ? shots.map((e) => {
      const v = visuals[e.step];
      const visualNote = !v ? "" : v.created
        ? `<br><span class="badge">baseline created: ${esc(v.baseline)}</span>`
        : `<br><span class="status ${v.passed ? "passed" : "failed"}">${esc(v.diff_percent)}% changed</span>
           <a href="${base}/visual/${e.step}-diff.png" target="_blank">diff</a>`;
      return `
      <figure>
        <a href="${base}/steps/${e.step}.png" target="_blank">
          <img loading="lazy" src="${base}/steps/${e.step}.png" alt="Step ${e.step}"></a>
        <figcaption><strong>Step ${e.step}</strong> · ${esc(ACTION_TYPES[e.type] || e.type)}
          <span class="status ${e.event === "step_failed" ? "failed" : e.healed ? "healed" : "passed"}">${e.event === "step_failed" ? "failed" : e.healed ? "healed" : "passed"}</span>
          <button class="sm" data-use-shot="${e.step}" title="Use as current screenshot for baseline/compare">Use</button><br>
          <span class="muted">${esc(e.target || "")} · ${esc((e.ts || "").replace("T", " ").slice(0, 19))}</span>${visualNote}</figcaption>
      </figure>`;
    }).join("") : `<p class="muted">Run a playback with “Screenshot every playback step” enabled to build the timeline.</p>`;
  }

  // ---------------------------------------------------------------- visual regression
  let visual = { captures: [], baselines: [] };
  const vurl = (kind, id) => `/api/p/${encodeURIComponent(project)}/ui/visual/${kind}/${encodeURIComponent(id)}.png?t=${Date.now()}`;
  function sourceUrl(source) {
    if (source.startsWith("capture:")) return vurl("capture", source.slice(8));
    const [, run, step] = source.split(":");
    return `/api/p/${encodeURIComponent(project)}/ui/runs/${run}/steps/${step}.png`;
  }
  async function loadVisual(selectSource) {
    visual = await api("/visual");
    const sources = visual.captures.map((c) => [`capture:${c.id}`, `${c.name || "capture"} · ${c.browser} · ${(c.created_at || "").replace("T", " ").slice(0, 19)} · ${c.source}`]);
    for (const e of S.playEvents.filter((x) => x.screenshot && S.playRun)) {
      sources.push([`run:${S.playRun.run_id}:${e.step}`, `Playback step ${e.step} · ${ACTION_TYPES[e.type] || e.type}`]);
    }
    const src = $("vis-source");
    const previous = selectSource || src.value;
    src.innerHTML = sources.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
    if (sources.some(([v]) => v === previous)) src.value = previous;
    const bl = $("vis-baseline");
    const prevBase = bl.value;
    bl.innerHTML = visual.baselines.map((b) => `<option value="${esc(b.id)}">${esc(b.id)}${b.recording ? ` · ${esc(b.recording)}` : ""}</option>`).join("");
    if (visual.baselines.some((b) => b.id === prevBase)) bl.value = prevBase;
    syncVisualButtons();
  }
  function syncVisualButtons() {
    $("vis-save").disabled = !$("vis-source").value;
    $("vis-compare").disabled = !($("vis-source").value && $("vis-baseline").value);
    $("vis-del-baseline").disabled = !$("vis-baseline").value;
  }
  function autoPickBaseline() {
    const capture = visual.captures.find((c) => `capture:${c.id}` === $("vis-source").value);
    if (!capture) return;
    const match = visual.baselines.find((b) => b.id.startsWith(`${capture.name}--${capture.browser}-`));
    if (match) $("vis-baseline").value = match.id;
  }

  // ---------------------------------------------------------------- state loading
  async function loadState() {
    const data = await api("/state");
    S.config = data.config;
    S.recordings = data.recordings;
    S.playbacks = data.playbacks;
    const open = $("cfg-open");
    const selected = S.current ? S.current.name : open.value;
    open.innerHTML = `<option value="">— new recording —</option>` + data.recordings.map((r) =>
      `<option value="${esc(r.name)}">${esc(r.name)} (${r.actions} actions, ${r.assertions} assertions)</option>`).join("");
    if (data.recordings.some((r) => r.name === selected)) open.value = selected;
    return data;
  }

  function fillConfigSelects() {
    $("cfg-language").innerHTML = S.config.languages.map((l) => `<option value="${l.value}" ${l.enabled ? "" : "disabled"}>${esc(l.label)}</option>`).join("");
    $("cfg-framework").innerHTML = S.config.frameworks.map((f) => `<option value="${f.value}" ${f.enabled ? "" : "disabled"}>${esc(f.label)}</option>`).join("");
  }

  async function openRecording(name, { keepPlayback = false } = {}) {
    const o = opts();
    const data = await api(`/recordings/${encodeURIComponent(name)}?${codeQuery()}`);
    S.current = data.recording;
    S.code = data.code;
    S.review = data.review || [];
    S.dirty = false;
    loadBreakpoints();
    if (!keepPlayback) { S.stepStatus = {}; S.inspection = {}; S.playEvents = []; S.summary = null; S.playRun = null; }
    $("cfg-name").value = name;
    $("cfg-open").value = name;
    $("cfg-url").value = data.recording.start_url;
    $("cfg-browser").value = data.recording.browser;
    render();
  }

  // ---------------------------------------------------------------- recording
  async function startRecording(overwrite = false) {
    const name = $("cfg-name").value.trim().toLowerCase();
    if (!/^[a-z][a-z0-9_]{0,49}$/.test(name)) throw new Error("Enter a recording name: lowercase letters, digits, underscores (start with a letter).");
    const url = $("cfg-url").value.trim();
    if (!/^https?:\/\/\S+$/i.test(url)) throw new Error("Target URL must start with http:// or https://");
    if (S.dirty && !confirm("Discard unsaved changes to the current recording?")) return;
    try {
      const data = await post("/record/start", { name, url, browser: $("cfg-browser").value, overwrite });
      S.recordRun = data.run;
    } catch (e) {
      if (!overwrite && /already exists/.test(e.message) && confirm(`${e.message}\n\nOverwrite it with a new recording?`)) return startRecording(true);
      throw e;
    }
    S.current = { name, start_url: url, actions: [] };
    S.code = null; S.dirty = false; S.stepStatus = {}; S.inspection = {}; S.playEvents = []; S.summary = null; S.playRun = null;
    setStatus("recording", "Recording… interact with the browser window that opened");
    switchTab("actions");
    render();
    pollRecording();
  }

  async function pollRecording() {
    if (!S.recordRun) return;
    let data;
    try { data = await api(`/record/live/${S.recordRun.run_id}`); } catch (e) { flash(e.message, "error"); return; }
    S.recordRun = data.run;
    S.current = data.recording;
    S.code = { test: { path: `recordings/test_${data.recording.name}.py (live preview)`, content: data.code, error: null }, pom: [] };
    $("cfg-current-url").textContent = data.current_url ? `Browser is at: ${data.current_url}` : "";
    if (data.run.status === "running") {
      setStatus("recording", `Recording… ${data.recording.actions.length} actions · ${data.network_count} requests observed`);
      render();
      setTimeout(pollRecording, 1000);
      return;
    }
    $("cfg-current-url").textContent = "";
    const name = data.recording.name;
    S.recordRun = null;
    await loadState();
    if (S.recordings.some((r) => r.name === name)) {
      await openRecording(name);
      setStatus("stopped", `Recording stopped · ${S.current.actions.length} actions saved to recordings/${name}.json`);
      flash(`Recording saved: recordings/${name}.json`, "ok");
    } else {
      setStatus("", "Recording stopped · nothing was captured");
      render();
    }
  }

  // ---------------------------------------------------------------- playback
  async function startPlayback() {
    if (S.dirty) await saveChanges();
    const o = opts();
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/play`, o);
    S.playRun = data.run; S.stepStatus = {}; S.inspection = {}; S.playEvents = []; S.summary = null;
    setStatus("playing", `Playing ${S.current.name} in ${o.browser}${o.headless ? " (headless)" : ""}…`);
    switchTab("actions");
    render();
    pollPlayback();
  }

  async function pollPlayback() {
    if (!S.playRun) return;
    let data;
    try { data = await api(`/runs/${S.playRun.run_id}`); } catch (e) { flash(e.message, "error"); return; }
    S.playRun = data.run;
    S.playEvents = data.events;
    S.summary = data.summary;
    S.stepStatus = {};
    for (const e of data.events) {
      const map = { step_started: "playing", step_passed: "passed", step_failed: "failed", step_skipped: "skipped" };
      if (map[e.event]) S.stepStatus[e.step] = e.event === "step_passed" && e.healed ? "healed" : map[e.event];
      if (e.inspection) S.inspection[e.step] = e.inspection;
    }
    render();
    if (data.run.status === "running") { setTimeout(pollPlayback, 800); return; }
    if (data.summary) {
      const ok = data.summary.status === "passed";
      const healedNote = data.summary.healed ? ` · ${data.summary.healed} healed (review in Healing tab)` : "";
      setStatus(ok ? "passed" : "failed", ok ? `Passed · ${data.summary.passed + (data.summary.healed || 0)}/${data.summary.total} steps in ${(data.summary.duration_ms / 1000).toFixed(1)} s${healedNote}`
        : `Failed at step ${data.summary.failure?.step ?? "?"} · ${data.summary.failure?.message ?? ""}`);
    } else {
      setStatus("failed", `Playback ended (${data.run.status}). ${data.log_tail ? "See log: " + data.log_tail.split("\n").filter(Boolean).slice(-1)[0] : ""}`);
    }
    await loadState();
    render();
  }

  // ---------------------------------------------------------------- editing
  function moveAction(i, delta) {
    const list = S.current.actions;
    const j = i + delta;
    [list[i], list[j]] = [list[j], list[i]];
    markDirty();
  }
  function markDirty() { S.dirty = true; S.stepStatus = {}; S.summary = null; render(); }

  async function saveChanges() {
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/save`, {
      actions: S.current.actions, start_url: $("cfg-url").value.trim() || S.current.start_url,
    });
    S.current = data.recording;
    S.dirty = false;
    await loadState();
    await openRecording(S.current.name);
    flash("Recording saved", "ok");
  }

  function openEditor(index, insertAt, assertionsOnly) {
    S.editIndex = index; S.editInsert = insertAt;
    const action = index !== null ? S.current.actions[index] : null;
    const types = Object.entries(ACTION_TYPES).filter(([k]) => !assertionsOnly || k.startsWith("assert_"));
    $("ed-type").innerHTML = types.map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
    $("editor-title").textContent = action ? `Edit step ${index + 1}` : assertionsOnly ? "Add assertion" : "Add action";
    const previous = insertAt !== null && insertAt > 0 ? S.current.actions[insertAt - 1] : null;
    const base = action || { type: assertionsOnly ? "assert_visible" : "click", target: previous?.target ? JSON.parse(JSON.stringify(previous.target)) : null, value: null, enabled: true };
    $("ed-type").value = base.type;
    const primary = base.target?.candidates?.[0] || { strategy: "testid", value: "", name: "" };
    $("ed-strategy").value = primary.strategy;
    $("ed-locator").value = primary.value || "";
    $("ed-name").value = primary.name || "";
    $("ed-target-name").value = base.target?.name || "";
    $("ed-candidates").innerHTML = (base.target?.candidates || []).map((c, ci) =>
      `<li><button type="button" class="sm" data-cand="${ci}">use</button><span class="badge">${esc(c.strategy)}</span><code>${esc(locatorText(c))}</code></li>`).join("") || "<li class='muted'>none</li>";
    $("ed-candidates").dataset.target = JSON.stringify(base.target || null);
    $("ed-value").value = base.type === "goto" || base.type === "wait_for_url" ? (base.url || base.value || "") : Array.isArray(base.value) ? base.value.join(",") : (base.value ?? "");
    $("ed-secret").value = base.secret || "";
    $("ed-mask").value = (base.options?.mask || []).join(", ");
    $("ed-max").value = base.options?.max_diff_percent ?? 0.1;
    $("ed-enabled").checked = base.enabled !== false;
    syncEditor();
    $("editor").showModal();
  }
  function syncEditor() {
    const type = $("ed-type").value;
    $("ed-target-block").hidden = PAGE_ACTIONS.has(type);
    $("ed-value-label").hidden = NO_VALUE.has(type);
    $("ed-name").disabled = $("ed-strategy").value !== "role";
    $("ed-visual-block").hidden = type !== "assert_visual";
  }
  function applyEditor() {
    const type = $("ed-type").value;
    const action = { type, enabled: $("ed-enabled").checked };
    const rawValue = $("ed-value").value;
    const secret = $("ed-secret").value.trim().toUpperCase();
    if (!PAGE_ACTIONS.has(type)) {
      const value = $("ed-locator").value.trim();
      if (!value) throw new Error("A locator value is required for this action");
      const chosen = { strategy: $("ed-strategy").value, value, name: $("ed-strategy").value === "role" ? ($("ed-name").value.trim() || null) : null };
      const original = JSON.parse($("ed-candidates").dataset.target || "null");
      const same = (c) => c.strategy === chosen.strategy && c.value === chosen.value && (c.name || null) === chosen.name;
      const match = (original?.candidates || []).find(same);
      if (match && match.nth != null) chosen.nth = match.nth;
      const others = (original?.candidates || []).filter((c) => !same(c));
      action.target = { name: $("ed-target-name").value.trim() || value, candidates: [chosen, ...others], fingerprint: original?.fingerprint || {} };
    } else {
      action.target = null;
      if (type === "goto" || type === "wait_for_url") action.url = rawValue.trim();
      if (type === "assert_visual") {
        const old = S.editIndex !== null ? S.current.actions[S.editIndex].options || {} : {};
        action.options = { ...old, mask: $("ed-mask").value.split(",").map((m) => m.trim()).filter(Boolean),
          max_diff_percent: Number($("ed-max").value) };
      }
    }
    if (secret) action.secret = secret;
    else if (!NO_VALUE.has(type)) action.value = type === "select" && rawValue.includes(",") ? rawValue.split(",").map((v) => v.trim()) : rawValue;
    const old = S.editIndex !== null ? S.current.actions[S.editIndex] : null;
    if (old) { action.url = action.url || old.url; action.timestamp = old.timestamp; action.note = old.note; }
    else if (S.current.actions.length) action.url = action.url || S.current.actions[Math.max(0, (S.editInsert ?? S.current.actions.length) - 1)].url;
    if (S.editIndex !== null) S.current.actions[S.editIndex] = action;
    else S.current.actions.splice(S.editInsert ?? S.current.actions.length, 0, action);
    markDirty();
  }

  // ---------------------------------------------------------------- tabs
  async function switchTab(tab) {
    document.querySelectorAll("#ws-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".ws-panel").forEach((p) => { p.hidden = p.dataset.panel !== tab; });
    if (tab === "config" && !S.configFiles) {
      S.configFiles = (await api("/config-files")).files;
      $("config-file").innerHTML = S.configFiles.map((f) => `<option>${esc(f.path)}</option>`).join("");
      showConfig();
    }
    if (tab === "network") await loadNetworkSources();
    if (tab === "screens") await loadVisual();
  }
  function showConfig() {
    const file = (S.configFiles || []).find((f) => f.path === $("config-file").value);
    $("config-view").innerHTML = file ? (file.path.endsWith(".py") ? highlight(file.content) : esc(file.content)) : "";
  }

  let networkRows = [];
  async function loadNetworkSources() {
    const sources = [];
    if (S.playRun) sources.push([`run:${S.playRun.run_id}`, `Playback ${S.playRun.run_id}`]);
    if (S.current) sources.push([`recording:${S.current.name}`, `Recording session: ${S.current.name}`]);
    for (const p of S.playbacks) if (!sources.some(([v]) => v === `run:${p.run_id}`)) sources.push([`run:${p.run_id}`, `${p.title} · ${p.started_at.replace("T", " ").slice(0, 16)}`]);
    const select = $("net-source");
    const previous = select.value;
    select.innerHTML = sources.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("") || "<option value=''>No sessions yet</option>";
    if (sources.some(([v]) => v === previous)) select.value = previous;
    await loadNetwork();
  }
  async function loadNetwork() {
    const source = $("net-source").value;
    networkRows = source ? (await api(`/network?source=${encodeURIComponent(source)}`)).requests : [];
    renderNetwork();
  }
  function renderNetwork() {
    const q = $("net-filter").value.trim().toLowerCase();
    const apiOnly = $("net-api").checked, failedOnly = $("net-failed").checked;
    const rows = networkRows.filter((r) => (!apiOnly || ["xhr", "fetch"].includes(r.resource_type))
      && (!failedOnly || r.outcome !== "ok")
      && (!q || `${r.method} ${r.status} ${r.resource_type} ${r.url}`.toLowerCase().includes(q)));
    $("net-body").innerHTML = rows.length ? rows.slice(0, 1500).map((r) => `<tr>
      <td><strong>${esc(r.method)}</strong></td><td><span class="status ${r.outcome === "ok" ? "passed" : "failed"}">${esc(r.status ?? "—")}</span></td>
      <td>${esc(r.resource_type)}</td><td>${r.duration_ms != null ? esc(r.duration_ms) + " ms" : "—"}</td>
      <td style="word-break:break-all"><code>${esc(r.url)}</code></td><td>${esc(r.outcome)}</td></tr>`).join("")
      : `<tr><td colspan="6" class="muted">No requests ${networkRows.length ? "match the filter" : "observed for this session"}.</td></tr>`;
  }

  // ---------------------------------------------------------------- wiring
  $("btn-record").addEventListener("click", guard(() => startRecording(false)));
  $("btn-stop").addEventListener("click", guard(async () => {
    await post("/record/stop", { run_id: S.recordRun.run_id });
    setStatus("recording", "Stopping… closing the browser and saving actions");
  }));
  $("btn-play").addEventListener("click", guard(startPlayback));
  $("btn-generate").addEventListener("click", guard(async () => {
    if (S.dirty) await saveChanges();
    const o = opts();
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/generate`, o);
    await loadState();
    await openRecording(S.current.name, { keepPlayback: true });
    flash(`Generated: ${data.written.join(", ")}`, "ok");
    switchTab("code");
  }));
  $("btn-pom").addEventListener("click", guard(async () => {
    if (S.dirty) await saveChanges();
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/pom`, opts());
    await loadState();
    await openRecording(S.current.name, { keepPlayback: true });
    flash(`Page objects written: ${data.written.join(", ")}`, "ok");
    switchTab("pom");
  }));
  $("btn-download").addEventListener("click", () => {
    const o = opts();
    window.location = `/api/p/${encodeURIComponent(project)}/ui/recordings/${encodeURIComponent(S.current.name)}/download?${codeQuery()}`;
  });
  $("btn-export").addEventListener("click", () => {
    window.location = `/api/p/${encodeURIComponent(project)}/ui/recordings/${encodeURIComponent(S.current.name)}/export`;
  });
  $("btn-copy").addEventListener("click", guard(async () => {
    const pomTab = !document.querySelector('[data-panel="pom"]').hidden;
    const text = pomTab ? ((S.code.pom || []).find((f) => f.path === $("pom-file").value) || {}).content : S.code.test.content;
    await navigator.clipboard.writeText(text || "");
    flash("Code copied to clipboard", "ok");
  }));
  $("btn-clear").addEventListener("click", () => {
    if ((S.current || S.code) && !confirm("Clear the workspace? Saved recordings on disk are not deleted.")) return;
    Object.assign(S, { current: null, code: null, dirty: false, stepStatus: {}, inspection: {}, playEvents: [], summary: null, playRun: null });
    $("cfg-open").value = ""; $("cfg-name").value = "";
    setStatus("", "Ready to record");
    render();
  });
  $("btn-delete").addEventListener("click", guard(async () => {
    if (!confirm(`Delete recordings/${S.current.name}.json? Generated files are kept.`)) return;
    await post(`/recordings/${encodeURIComponent(S.current.name)}/delete`);
    $("btn-clear").click();
    await loadState();
    render();
  }));
  $("btn-import").addEventListener("click", () => $("import-file").click());
  $("import-file").addEventListener("change", guard(async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    let payload;
    try { payload = JSON.parse(await file.text()); } catch { throw new Error("The selected file is not valid JSON"); }
    let name = null;
    for (;;) {
      try {
        const data = await post("/recordings/import", { recording: payload, name });
        await loadState();
        await openRecording(data.recording.name);
        flash(`Imported recording ${data.recording.name}`, "ok");
        return;
      } catch (e) {
        if (!/already exists|Recording name/.test(e.message)) throw e;
        name = prompt(`${e.message}\nEnter a new recording name:`, `${payload.name || "imported"}_copy`);
        if (!name) return;
      }
    }
  }));
  $("cfg-open").addEventListener("change", guard(async () => {
    const name = $("cfg-open").value;
    if (S.dirty && !confirm("Discard unsaved changes?")) return;
    if (name) await openRecording(name);
    else $("btn-clear").click();
  }));
  for (const id of ["opt-comments", "opt-pretty", "opt-healing-code"]) {
    $(id).addEventListener("change", guard(async () => { if (S.current && !S.dirty && S.recordings.some((r) => r.name === S.current.name)) await openRecording(S.current.name, { keepPlayback: true }); }));
  }
  $("btn-save").addEventListener("click", guard(saveChanges));
  $("btn-add-action").addEventListener("click", () => openEditor(null, S.current.actions.length, false));
  $("btn-add-assert").addEventListener("click", () => openEditor(null, S.current.actions.length, true));
  $("actions-body").addEventListener("click", (event) => {
    const btn = event.target.closest("button[data-op]");
    if (!btn) return;
    const i = Number(btn.dataset.i);
    const list = S.current.actions;
    switch (btn.dataset.op) {
      case "up": moveAction(i, -1); break;
      case "down": moveAction(i, 1); break;
      case "dup": list.splice(i + 1, 0, JSON.parse(JSON.stringify(list[i]))); markDirty(); break;
      case "edit": openEditor(i, null, false); break;
      case "assert": openEditor(null, i + 1, true); break;
      case "toggle": list[i].enabled = list[i].enabled === false; markDirty(); break;
      case "del": if (confirm(`Delete step ${i + 1}?`)) { list.splice(i, 1); markDirty(); } break;
    }
  });
  $("ed-type").addEventListener("change", syncEditor);
  $("ed-strategy").addEventListener("change", syncEditor);
  $("ed-candidates").addEventListener("click", (event) => {
    const btn = event.target.closest("button[data-cand]");
    if (!btn) return;
    const target = JSON.parse($("ed-candidates").dataset.target);
    const c = target.candidates[Number(btn.dataset.cand)];
    $("ed-strategy").value = c.strategy; $("ed-locator").value = c.value; $("ed-name").value = c.name || "";
    syncEditor();
  });
  $("editor").addEventListener("close", () => {
    if ($("editor").returnValue !== "ok") return;
    try { applyEditor(); } catch (e) { flash(e.message, "error"); }
  });
  $("btn-run-test").addEventListener("click", guard(async () => {
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/run-test`, { ...opts(), pom: false });
    window.open(`/p/${encodeURIComponent(project)}/runs/${data.run.run_id}`, "_blank");
  }));
  $("btn-run-pom").addEventListener("click", guard(async () => {
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/run-test`, { ...opts(), pom: true });
    window.open(`/p/${encodeURIComponent(project)}/runs/${data.run.run_id}`, "_blank");
  }));
  $("heal-body").addEventListener("click", guard(async (event) => {
    const btn = event.target.closest("button[data-accept]");
    if (!btn) return;
    if (S.dirty) throw new Error("Save or discard your edits before accepting a heal.");
    const step = Number(btn.dataset.accept);
    await post(`/recordings/${encodeURIComponent(S.current.name)}/heal/accept`, { run_id: S.playRun.run_id, step });
    S.playEvents = S.playEvents.filter((e) => !(e.event === "healed" && e.step === step));
    await openRecording(S.current.name, { keepPlayback: true });
    flash(`Step ${step}: healed locator is now the primary locator. Regenerate code to apply it to tests.`, "ok");
  }));
  $("vis-capture").addEventListener("click", guard(async () => {
    const btn = $("vis-capture");
    btn.disabled = true;
    btn.textContent = "Capturing…";
    try {
      const data = await post("/visual/capture", {
        url: $("vis-url").value.trim(), name: $("vis-name").value.trim(), mask: $("vis-mask").value,
        full_page: $("vis-full").checked, browser: $("cfg-browser").value, from_recording: $("vis-from-rec").checked,
      });
      await loadVisual(`capture:${data.capture.id}`);
      autoPickBaseline();
      syncVisualButtons();
      flash(`Captured ${data.capture.name} (${data.capture.source})`, "ok");
    } finally {
      btn.disabled = false;
      btn.innerHTML = "&#128247; Capture";
    }
  }));
  $("vis-save").addEventListener("click", guard(async () => {
    const source = $("vis-source").value;
    const capture = visual.captures.find((c) => `capture:${c.id}` === source);
    const suggested = $("vis-name").value.trim() || capture?.name || (S.current ? `${S.current.name}_step_${source.split(":")[2]}` : "baseline");
    const name = prompt("Baseline name (lowercase letters, digits, _ - .):", suggested.toLowerCase());
    if (!name) return;
    const data = await post("/visual/baseline", { source, name, recording: S.current?.name || "" });
    await loadVisual(source);
    $("vis-baseline").value = data.baseline.id;
    syncVisualButtons();
    flash(`Baseline saved: visual_baselines/${data.baseline.id}.png`, "ok");
  }));
  $("vis-compare").addEventListener("click", guard(async () => {
    const source = $("vis-source").value, baseline = $("vis-baseline").value;
    const data = await post("/visual/compare", {
      source, baseline, pixel_threshold: Number($("vis-threshold").value), max_diff_percent: Number($("vis-max").value),
    });
    const r = data.result;
    $("vis-verdict").className = `alert ${r.passed ? "ok" : "error"}`;
    $("vis-verdict").innerHTML = `<strong>${r.passed ? "Match" : "Visual difference"}:</strong> ${esc(r.message)}`
      + (r.changed_region ? ` Changed region x=${r.changed_region[0]}, y=${r.changed_region[1]}, ${r.changed_region[2]}×${r.changed_region[3]} px.` : "")
      + (r.warnings.length ? `<br>⚠ ${esc(r.warnings.join("; "))}` : "");
    $("vis-img-base").src = vurl("baseline", baseline);
    $("vis-img-actual").src = sourceUrl(source);
    $("vis-img-diff").src = vurl("diff", data.result.id);
    $("vis-result").hidden = false;
  }));
  $("vis-clear").addEventListener("click", guard(async () => {
    if (!confirm("Delete all captures and comparison results? Baselines are kept.")) return;
    const data = await post("/visual/clear");
    $("vis-result").hidden = true;
    await loadVisual();
    flash(`Removed ${data.removed} screenshot(s)`, "ok");
  }));
  $("vis-del-baseline").addEventListener("click", guard(async () => {
    const key = $("vis-baseline").value;
    if (!confirm(`Delete baseline ${key}? Visual checks using it will create a new baseline next run.`)) return;
    await post(`/visual/baselines/${encodeURIComponent(key)}/delete`);
    await loadVisual();
  }));
  $("vis-source").addEventListener("change", () => { autoPickBaseline(); syncVisualButtons(); });
  $("vis-baseline").addEventListener("change", syncVisualButtons);
  $("timeline").addEventListener("click", guard(async (event) => {
    const btn = event.target.closest("button[data-use-shot]");
    if (!btn) return;
    await loadVisual(`run:${S.playRun.run_id}:${btn.dataset.useShot}`);
    flash(`Playback step ${btn.dataset.useShot} selected as the current screenshot`, "ok");
  }));
  $("dbg-start").addEventListener("click", guard(async () => {
    const o = opts();
    const data = await post(`/recordings/${encodeURIComponent(S.current.name)}/debug/start`, {
      browser: o.browser, headless: o.headless, environment: o.environment, healing: o.healing,
      breakpoints: [...S.breakpoints],
    });
    S.dbgRun = data.run;
    S.dbgEvents = [];
    setStatus("playing", "Debugging · starting browser…");
    render();
    pollDebug();
  }));
  $("dbg-step").addEventListener("click", guard(() => debugCommand("step")));
  $("dbg-continue").addEventListener("click", guard(() => debugCommand("continue")));
  $("dbg-pause").addEventListener("click", guard(() => debugCommand("pause")));
  $("dbg-skip").addEventListener("click", guard(() => debugCommand("skip")));
  $("dbg-stop").addEventListener("click", guard(() => debugCommand("stop")));
  $("dbg-actions").addEventListener("click", guard(async (event) => {
    const btn = event.target.closest("button[data-bp]");
    if (!btn) return;
    const step = Number(btn.dataset.bp);
    if (S.breakpoints.has(step)) S.breakpoints.delete(step); else S.breakpoints.add(step);
    saveBreakpoints();
    if (S.dbgRun && S.dbgRun.status === "running") await debugCommand("breakpoints", { breakpoints: [...S.breakpoints] });
    render();
  }));
  $("pom-file").addEventListener("change", renderPom);
  $("config-file").addEventListener("change", showConfig);
  $("net-source").addEventListener("change", guard(loadNetwork));
  for (const id of ["net-filter", "net-api", "net-failed"]) $(id).addEventListener("input", renderNetwork);
  document.querySelectorAll("#ws-tabs button").forEach((b) => b.addEventListener("click", guard(() => switchTab(b.dataset.tab))));
  window.addEventListener("beforeunload", (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });

  // ---------------------------------------------------------------- boot
  guard(async () => {
    const data = await loadState();
    fillConfigSelects();
    if (data.active_recording && data.active_recording.extra?.mode === "structured") {
      S.recordRun = data.active_recording;
      $("cfg-name").value = data.active_recording.extra.recording;
      setStatus("recording", "Recording in progress…");
      pollRecording();
      return;
    }
    const running = data.playbacks.find((p) => p.status === "running");
    const debugging = (data.debug_sessions || []).find((p) => p.status === "running");
    if (debugging) {
      await openRecording(debugging.extra.recording);
      S.dbgRun = debugging;
      switchTab("debug");
      pollDebug();
      return;
    }
    if (running) {
      await openRecording(running.extra.recording, { keepPlayback: true });
      S.playRun = running;
      setStatus("playing", `Playing ${running.extra.recording}…`);
      pollPlayback();
      return;
    }
    render();
  })();
})();
