// API Studio client. Every control calls a real backend operation (see portal/api_studio.py).
(() => {
  "use strict";
  const root = document.getElementById("api-studio");
  if (!root) return;
  const project = root.dataset.project;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const S = {
    meta: null, current: null, savedName: null, dirty: false, sel: -1,
    results: {}, javaFiles: [], runPoll: null, runId: null,
  };

  // ---------------------------------------------------------------- helpers
  async function api(path, options = {}) {
    const response = await fetch(`/api/p/${encodeURIComponent(project)}/api${path}`, {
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
  const guard = (fn) => async (...args) => { try { await fn(...args); } catch (e) { flash(e.message, "error"); } };
  function setStatus(kind, text) { $("status-dot").className = `dot ${kind}`; $("status-text").textContent = text; }
  const req = () => (S.current && S.sel >= 0 ? S.current.requests[S.sel] : null);
  const markDirty = () => { S.dirty = true; renderHeader(); };

  function defaultRequest(n) {
    return {
      name: `Request ${n}`, method: "GET", path: "/", params: {}, headers: {}, body: null,
      auth: { type: "inherit" }, enabled: true, extract: [],
      assertions: [{ type: "status", path: "", value: [200] }, { type: "response_time", path: "", value: 2000 }],
    };
  }
  const parseLines = (text, sep) => Object.fromEntries(text.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
    const i = l.indexOf(sep);
    return i < 0 ? [l, ""] : [l.slice(0, i).trim(), l.slice(i + sep.length).trim()];
  }));
  const formatLines = (obj, sep) => Object.entries(obj || {}).map(([k, v]) => `${k}${sep}${v}`).join("\n");

  function jsonPath(doc, path) {
    let text = (path || "").trim();
    if (text === "" || text === "$") return doc;
    text = text.replace(/^\$\.?/, "");
    let cur = doc;
    const re = /\.?([A-Za-z_$][\w$-]*)|\[(\d+)\]|\["([^"]+)"\]/y;
    let m;
    while (re.lastIndex < text.length && (m = re.exec(text))) {
      const key = m[2] !== undefined ? Number(m[2]) : m[3] !== undefined ? m[3] : m[1];
      if (cur === null || typeof cur !== "object" || !(key in cur)) throw new Error(`Path '${path}' not found in the response`);
      cur = cur[key];
    }
    if (re.lastIndex !== text.length) throw new Error(`Invalid JSON path '${path}'`);
    return cur;
  }
  function pathsOf(doc, prefix = "", out = [], depth = 0) {
    if (out.length > 300 || depth > 6 || doc === null || typeof doc !== "object") return out;
    if (Array.isArray(doc)) { if (doc.length) { out.push(`${prefix}[0]`); pathsOf(doc[0], `${prefix}[0]`, out, depth + 1); } return out; }
    for (const [k, v] of Object.entries(doc)) {
      const p = /^[A-Za-z_]\w*$/.test(k) ? (prefix ? `${prefix}.${k}` : k) : `${prefix}["${k}"]`;
      out.push(p);
      pathsOf(v, p, out, depth + 1);
    }
    return out;
  }

  // ---------------------------------------------------------------- auth editor (collection + request)
  function renderAuth(prefix, auth, allowInherit) {
    const types = S.meta.auth_types.filter((t) => allowInherit || t !== "inherit");
    $(`${prefix}-auth-type`).innerHTML = types.map((t) => `<option ${t === auth.type ? "selected" : ""}>${t}</option>`).join("");
    const field = (key, label, placeholder) =>
      `<label>${label} <input data-auth="${key}" value="${esc(auth[key] || "")}" placeholder="${esc(placeholder)}" class="mono"></label>`;
    const fields = {
      bearer: field("token", "Token", "${API_TOKEN} or {{token}}"),
      basic: field("username", "Username", "${API_USERNAME} or literal") + field("password", "Password", "${API_PASSWORD}"),
      api_key: field("header", "Header", "X-API-Key") + field("value", "Key", "${API_KEY}"),
    };
    $(`${prefix}-auth-fields`).innerHTML = fields[auth.type] || `<span class="muted">${auth.type === "inherit" ? "Uses the collection's default auth." : "No authentication."}</span>`;
  }
  function readAuth(prefix) {
    const auth = { type: $(`${prefix}-auth-type`).value };
    $(`${prefix}-auth-fields`).querySelectorAll("[data-auth]").forEach((el) => { auth[el.dataset.auth] = el.value.trim(); });
    if (auth.type === "api_key" && !auth.header) auth.header = "X-API-Key";
    return auth;
  }

  // ---------------------------------------------------------------- rendering
  function renderHeader() {
    const c = S.current;
    $("ws-title").textContent = c ? `${c.name || "unnamed"} · ${c.requests.length} requests${S.dirty ? " · unsaved" : ""}` : "";
    const saved = !!S.savedName;
    $("btn-save").disabled = !c;
    for (const id of ["btn-run", "btn-pytest", "btn-java", "btn-zip", "btn-zip-2", "btn-delete", "btn-pytest-write"]) $(id).disabled = !saved;
    $("btn-export").disabled = !c;
    for (const id of ["btn-add"]) $(id).disabled = !c;
    for (const id of ["btn-dup", "btn-remove", "btn-up", "btn-down"]) $(id).disabled = !req();
    const has = S.meta?.collections.find((x) => x.name === S.savedName)?.has_test;
    $("btn-pytest-run").disabled = !has;
  }

  function renderState() {
    const m = S.meta;
    $("col-open").innerHTML = `<option value="">— new collection —</option>` + m.collections.map((c) =>
      `<option value="${esc(c.name)}" ${c.name === S.savedName ? "selected" : ""}>${esc(c.name)}${c.error ? " (invalid)" : ` · ${c.requests} requests`}</option>`).join("");
    $("schema-list").innerHTML = m.schemas.map((s) => `<option value="${esc(s)}">`).join("");
    $("env-vars").textContent = m.env_vars.length ? `Defined in .env: ${m.env_vars.join(", ")}` : "No .env values defined for this project yet.";
    $("col-base").value = m.base_urls[$("col-env").value] || "";
    $("ed-method").innerHTML = m.methods.map((x) => `<option>${x}</option>`).join("");
    renderRuns();
  }

  function renderCollection() {
    const c = S.current;
    $("col-name").value = c ? c.name : "";
    $("col-desc").value = c?.description || "";
    $("col-vars").value = c && Object.keys(c.variables || {}).length ? JSON.stringify(c.variables) : "";
    renderAuth("col", c?.auth || { type: "none" }, false);
    renderRequests();
    renderEditor();
    renderHeader();
  }

  function resultCell(step) {
    const ev = S.results[step];
    if (!ev) return `<span class="muted">—</span>`;
    if (ev.skipped) return `<span class="status skipped">skipped</span>`;
    const status = ev.response ? ` ${ev.response.status} · ${Math.round(ev.response.elapsed_ms)} ms` : "";
    return `<span class="status ${ev.passed ? "passed" : "failed"}">${ev.passed ? "passed" : "failed"}</span>${esc(status)}`;
  }

  function renderRequests() {
    const c = S.current;
    $("req-hint").textContent = c ? "Click a request to edit it. Requests run top to bottom." : "Create or open a collection.";
    if (!c || !c.requests.length) {
      $("req-list").innerHTML = `<tr><td colspan="6" class="muted">No requests.</td></tr>`;
      return;
    }
    $("req-list").innerHTML = c.requests.map((r, i) => `
      <tr data-row="${i}" style="cursor:pointer" class="${i === S.sel ? "selected" : ""}">
        <td>${i + 1}</td><td><span class="badge">${esc(r.method)}</span></td>
        <td>${esc(r.name)}${r.enabled ? "" : ` <span class="badge">disabled</span>`}</td>
        <td><code>${esc(r.path)}</code></td>
        <td>${r.assertions.length}${r.extract.length ? ` · ${r.extract.length} extract` : ""}</td>
        <td>${resultCell(i + 1)}</td>
      </tr>`).join("");
  }

  function renderEditor() {
    const r = req();
    $("editor").hidden = !r;
    if (!r) return;
    $("ed-step").textContent = `#${S.sel + 1}`;
    $("ed-method").value = r.method;
    $("ed-path").value = r.path;
    $("ed-name").value = r.name;
    $("ed-enabled").checked = r.enabled !== false;
    $("ed-params").value = formatLines(r.params, "=");
    $("ed-headers").value = formatLines(r.headers, ": ");
    $("ed-body").value = r.body === null || r.body === undefined ? "" : JSON.stringify(r.body, null, 2);
    $("ed-body-error").textContent = "";
    renderAuth("ed", r.auth || { type: "inherit" }, true);
    renderAssertions();
    renderExtracts();
    renderResponse();
  }

  function renderAssertions() {
    const r = req();
    const types = S.meta.assertion_types;
    $("ed-asserts").innerHTML = r.assertions.map((a, i) => {
      const needsPath = ["header", "json_equals", "json_exists", "json_type", "json_length"].includes(a.type);
      const value = a.type === "status" ? (a.value || []).join(",") : a.value === null || a.value === undefined ? "" : typeof a.value === "string" ? a.value : JSON.stringify(a.value);
      const valueInput = a.type === "json_exists" ? `<span class="muted">—</span>`
        : a.type === "json_type" ? `<select data-a="value" data-i="${i}">${S.meta.json_types.map((t) => `<option ${t === a.value ? "selected" : ""}>${t}</option>`).join("")}</select>`
        : `<input data-a="value" data-i="${i}" value="${esc(value)}" class="mono" placeholder="${a.type === "status" ? "200,201" : a.type === "json_equals" ? "JSON value, e.g. 1 or \"text\"" : ""}" ${a.type === "schema" ? 'list="schema-list"' : ""}>`;
      return `<tr>
        <td><select data-a="type" data-i="${i}">${Object.entries(types).map(([k, v]) => `<option value="${k}" ${k === a.type ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></td>
        <td>${needsPath ? `<input data-a="path" data-i="${i}" value="${esc(a.path || "")}" class="mono" placeholder="${a.type === "header" ? "Content-Type" : "data.id"}">` : ""}</td>
        <td>${valueInput}</td>
        <td><button class="sm" data-a-del="${i}">&times;</button></td></tr>`;
    }).join("") || `<tr><td class="muted">No assertions: add at least a status check.</td></tr>`;
  }
  function renderExtracts() {
    const r = req();
    $("ed-extracts").innerHTML = r.extract.map((e, i) => `<tr>
      <td><input data-x="var" data-i="${i}" value="${esc(e.var)}" placeholder="token"></td>
      <td><select data-x="source" data-i="${i}"><option ${e.source === "json" ? "selected" : ""}>json</option><option ${e.source === "header" ? "selected" : ""}>header</option></select></td>
      <td><input data-x="path" data-i="${i}" value="${esc(e.path)}" class="mono" placeholder="${e.source === "header" ? "Location" : "accessToken"}"></td>
      <td><button class="sm" data-x-del="${i}">&times;</button></td></tr>`).join("")
      || `<tr><td class="muted">Nothing extracted. Use <code>{{name}}</code> in later requests after extracting.</td></tr>`;
  }

  function renderResponse() {
    const ev = S.results[S.sel + 1];
    $("resp").hidden = !ev;
    $("resp-empty").hidden = !!ev;
    if (!ev) return;
    const r = ev.response;
    $("resp-status").textContent = r ? r.status : "—";
    $("resp-time").textContent = r ? `${Math.round(r.elapsed_ms)} ms` : "—";
    $("resp-size").textContent = r ? `${r.size} B` : "—";
    $("resp-result").innerHTML = ev.skipped ? "skipped" : `<span class="status ${ev.passed ? "passed" : "failed"}">${ev.passed ? "passed" : "failed"}</span>`;
    $("resp-error").hidden = !ev.error;
    $("resp-error").textContent = ev.error || "";
    $("resp-checks").innerHTML = (ev.assertions || []).map((a) =>
      `<li><span class="status ${a.passed ? "passed" : "failed"}">${a.passed ? "pass" : "fail"}</span> ${esc(a.description)} <span class="muted">— ${esc(a.message)}</span></li>`).join("");
    const ex = Object.entries(ev.extracted || {});
    $("resp-extracted").innerHTML = ex.length ? `Extracted: ${ex.map(([k, v]) => `<code>{{${esc(k)}}}</code> = <code>${esc(JSON.stringify(v))}</code>`).join(", ")}` : "";
    $("resp-headers").textContent = r ? Object.entries(r.headers).map(([k, v]) => `${k}: ${v}`).join("\n") : "";
    $("resp-body").textContent = !r ? "" : r.kind === "json" ? JSON.stringify(r.body, null, 2) : r.body;
    $("pick-paths").innerHTML = r && r.kind === "json" ? pathsOf(r.body).map((p) => `<option value="${esc(p)}">`).join("") : "";
  }

  function renderRuns() {
    const runs = S.meta.runs;
    $("run-list").innerHTML = runs.length ? runs.map((m) => `<tr>
      <td>${esc(m.started_at.replace("T", " ").slice(0, 19))}</td><td>${esc(m.extra.collection)}</td><td>${esc(m.extra.environment || "")}</td>
      <td><span class="status ${esc(m.status)}">${esc(m.status)}</span></td>
      <td class="actions"><button class="sm" data-run="${esc(m.run_id)}">Results</button>
        <a href="/p/${encodeURIComponent(project)}/runs/${encodeURIComponent(m.run_id)}">Log</a>
        ${m.has_report ? `<a target="_blank" href="/p/${encodeURIComponent(project)}/runs/${encodeURIComponent(m.run_id)}/report">Report</a>` : ""}</td></tr>`).join("")
      : `<tr><td colspan="5" class="muted">No collection runs yet.</td></tr>`;
  }

  function renderRunDetail(events) {
    const summary = events.find((e) => e.event === "summary");
    const steps = events.filter((e) => e.event === "request");
    $("run-summary").hidden = !summary;
    if (summary) {
      $("run-summary").innerHTML = ["total", "passed", "failed", "skipped"].map((k) => `<div><span class="muted">${k}</span><b>${summary[k]}</b></div>`).join("")
        + `<div><span class="muted">duration</span><b>${summary.duration_ms} ms</b></div><div><span class="muted">status</span><b>${esc(summary.status)}</b></div>`;
    }
    $("run-detail").innerHTML = steps.map((e) => `<tr><td>${e.step}</td>
      <td><b>${esc(e.method)}</b> <code>${esc(e.url || e.path)}</code><br><small>${esc(e.name)}</small></td>
      <td>${e.response ? `${e.response.status} · ${Math.round(e.response.elapsed_ms)} ms` : ""}</td>
      <td>${e.skipped ? `<span class="status skipped">skipped</span>` : `<span class="status ${e.passed ? "passed" : "failed"}">${e.passed ? "passed" : "failed"}</span>`}</td>
      <td><ul style="margin:0;padding-left:16px">${(e.assertions || []).filter((a) => !a.passed).map((a) => `<li>${esc(a.description)}: ${esc(a.message)}</li>`).join("")}${e.error ? `<li>${esc(e.error)}</li>` : ""}</ul></td></tr>`).join("");
  }

  // ---------------------------------------------------------------- reading the forms
  function readCollection() {
    const c = S.current;
    c.description = $("col-desc").value;
    c.auth = readAuth("col");
    const raw = $("col-vars").value.trim();
    try { c.variables = raw ? JSON.parse(raw) : {}; } catch { throw new Error("Variables must be a JSON object"); }
  }
  function readRequestFields() {
    const r = req();
    if (!r) return;
    r.method = $("ed-method").value;
    r.path = $("ed-path").value.trim();
    r.name = $("ed-name").value.trim();
    r.enabled = $("ed-enabled").checked;
    r.params = parseLines($("ed-params").value, "=");
    r.headers = parseLines($("ed-headers").value, ":");
    r.auth = readAuth("ed");
    const raw = $("ed-body").value.trim();
    try {
      r.body = raw ? JSON.parse(raw) : null;
      $("ed-body-error").textContent = "";
    } catch (e) {
      $("ed-body-error").textContent = `invalid JSON: ${e.message}`;
      throw new Error("The request body is not valid JSON");
    }
  }
  function syncAll() {
    if (!S.current) throw new Error("Create or open a collection first");
    readCollection();
    readRequestFields();
  }
  function coerceValue(type, text) {
    if (type === "status") return text.split(",").map((v) => v.trim()).filter(Boolean).map(Number);
    if (type === "response_time" || type === "json_length") return Number(text);
    if (type === "json_equals") { try { return JSON.parse(text); } catch { return text; } }
    return text;
  }

  // ---------------------------------------------------------------- loading
  async function refreshState() {
    S.meta = await api("/state");
    renderState();
    renderHeader();
  }
  async function openCollection(name) {
    const data = await api(`/collections/${encodeURIComponent(name)}`);
    S.current = data.collection;
    S.savedName = name;
    S.sel = S.current.requests.length ? 0 : -1;
    S.results = {};
    S.dirty = false;
    renderCollection();
    setStatus("ok", `Opened ${name}`);
  }
  async function save() {
    syncAll();
    const name = $("col-name").value.trim();
    if (!/^[a-z][a-z0-9_]{0,49}$/.test(name)) throw new Error("Collection name: lowercase letters, digits and underscores, starting with a letter");
    const data = await post(`/collections/${encodeURIComponent(name)}/save`, { collection: { ...S.current, name }, create: name !== S.savedName });
    S.current = data.collection;
    S.savedName = name;
    S.dirty = false;
    await refreshState();
    renderCollection();
    setStatus("ok", `Saved ${name}`);
  }
  const ensureSaved = async () => { if (S.dirty || !S.savedName) await save(); };

  // ---------------------------------------------------------------- events: collection
  $("col-env").addEventListener("change", () => { $("col-base").value = S.meta.base_urls[$("col-env").value] || ""; });
  $("col-open").addEventListener("change", guard(async () => {
    const name = $("col-open").value;
    if (S.dirty && !confirm("Discard unsaved changes?")) { $("col-open").value = S.savedName || ""; return; }
    if (name) await openCollection(name);
    else { S.current = null; S.savedName = null; S.sel = -1; renderCollection(); }
  }));
  $("btn-new").addEventListener("click", guard(async () => {
    if (S.dirty && !confirm("Discard unsaved changes?")) return;
    S.current = { name: $("col-name").value.trim() || "", description: "", auth: { type: "none" }, variables: {}, requests: [defaultRequest(1)] };
    S.savedName = null; S.sel = 0; S.results = {}; S.dirty = true;
    renderCollection();
    $("col-name").focus();
    setStatus("", "New collection: name it, edit the first request and press Send");
  }));
  $("col-auth-type").addEventListener("change", () => { if (S.current) { S.current.auth = { type: $("col-auth-type").value }; renderAuth("col", S.current.auth, false); markDirty(); } });
  for (const id of ["col-desc", "col-vars", "col-name"]) $(id).addEventListener("input", () => S.current && markDirty());
  $("col-auth-fields").addEventListener("input", () => S.current && markDirty());

  $("btn-save").addEventListener("click", guard(save));
  $("btn-delete").addEventListener("click", guard(async () => {
    if (!S.savedName || !confirm(`Delete collection '${S.savedName}'?`)) return;
    await post(`/collections/${encodeURIComponent(S.savedName)}/delete`);
    S.current = null; S.savedName = null; S.sel = -1; S.dirty = false;
    await refreshState();
    renderCollection();
    setStatus("", "Collection deleted");
  }));
  $("btn-export").addEventListener("click", guard(async () => {
    syncAll();
    const blob = new Blob([JSON.stringify({ ...S.current, name: $("col-name").value.trim() || S.current.name }, null, 2)], { type: "application/json" });
    const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${$("col-name").value.trim() || "collection"}.json` });
    link.click();
    URL.revokeObjectURL(link.href);
  }));
  $("btn-import").addEventListener("click", () => $("import-file").click());
  $("import-file").addEventListener("change", guard(async () => {
    const file = $("import-file").files[0];
    $("import-file").value = "";
    if (!file) return;
    let collection;
    try { collection = JSON.parse(await file.text()); } catch { throw new Error("The file is not valid JSON"); }
    let data;
    try { data = await post("/import", { collection }); } catch (e) {
      if (!/already exists/.test(e.message) || !confirm(`${e.message}. Overwrite?`)) throw e;
      data = await post("/import", { collection, overwrite: true });
    }
    await refreshState();
    await openCollection(data.collection.name);
    flash(`Imported ${data.collection.name}`, "success");
  }));

  // ---------------------------------------------------------------- events: requests
  $("req-list").addEventListener("click", guard(async (event) => {
    const row = event.target.closest("tr[data-row]");
    if (!row) return;
    if (S.sel >= 0) readRequestFields();
    S.sel = Number(row.dataset.row);
    renderRequests(); renderEditor(); renderHeader();
  }));
  $("btn-add").addEventListener("click", guard(async () => {
    if (S.sel >= 0) readRequestFields();
    S.current.requests.push(defaultRequest(S.current.requests.length + 1));
    S.sel = S.current.requests.length - 1;
    markDirty(); renderRequests(); renderEditor();
  }));
  $("btn-dup").addEventListener("click", guard(async () => {
    readRequestFields();
    const copy = JSON.parse(JSON.stringify(req()));
    copy.name = `${copy.name} (copy)`.slice(0, 80);
    S.current.requests.splice(S.sel + 1, 0, copy);
    S.sel += 1; S.results = {};
    markDirty(); renderRequests(); renderEditor();
  }));
  $("btn-remove").addEventListener("click", () => {
    if (!req() || !confirm(`Delete request '${req().name}'?`)) return;
    S.current.requests.splice(S.sel, 1);
    S.sel = Math.min(S.sel, S.current.requests.length - 1);
    S.results = {};
    markDirty(); renderRequests(); renderEditor();
  });
  const move = (delta) => guard(async () => {
    readRequestFields();
    const to = S.sel + delta;
    if (to < 0 || to >= S.current.requests.length) return;
    const list = S.current.requests;
    [list[S.sel], list[to]] = [list[to], list[S.sel]];
    S.sel = to; S.results = {};
    markDirty(); renderRequests(); renderEditor();
  });
  $("btn-up").addEventListener("click", move(-1));
  $("btn-down").addEventListener("click", move(1));

  // field edits update the model on change; list labels refresh immediately
  $("editor").addEventListener("change", guard(async (event) => {
    const el = event.target;
    const r = req();
    if (!r) return;
    if (el.dataset.a) {
      const a = r.assertions[Number(el.dataset.i)];
      if (el.dataset.a === "type") {
        const defaults = { status: [200], response_time: 2000, json_type: "string", json_length: 1, json_exists: null };
        a.type = el.value;
        a.path = "";
        a.value = el.value in defaults ? defaults[el.value] : "";
        renderAssertions();
      }
      else if (el.dataset.a === "path") a.path = el.value.trim();
      else a.value = coerceValue(a.type, el.value.trim());
    } else if (el.dataset.x) {
      const x = r.extract[Number(el.dataset.i)];
      x[el.dataset.x] = el.value.trim();
      if (el.dataset.x === "source") renderExtracts();
    } else if (el.id === "ed-auth-type") {
      r.auth = { type: el.value };
      renderAuth("ed", r.auth, true);
    } else {
      readRequestFields();
    }
    markDirty();
    renderRequests();
  }));
  $("editor").addEventListener("click", (event) => {
    const r = req();
    const del = event.target.closest("[data-a-del],[data-x-del]");
    if (!r || !del) return;
    if (del.dataset.aDel !== undefined) { r.assertions.splice(Number(del.dataset.aDel), 1); renderAssertions(); }
    else { r.extract.splice(Number(del.dataset.xDel), 1); renderExtracts(); }
    markDirty(); renderRequests();
  });
  $("ed-add-assert").addEventListener("click", () => { req().assertions.push({ type: "json_exists", path: "", value: null }); renderAssertions(); markDirty(); renderRequests(); });
  $("ed-add-extract").addEventListener("click", () => { req().extract.push({ var: "", source: "json", path: "" }); renderExtracts(); markDirty(); renderRequests(); });

  // ---------------------------------------------------------------- send / build checks
  $("btn-send").addEventListener("click", guard(async () => {
    syncAll();
    const upto = S.sel + 1;
    $("btn-send").disabled = true;
    setStatus("running", `Sending request ${upto}${upto > 1 ? ` (with ${upto - 1} before it)` : ""}…`);
    try {
      const name = $("col-name").value.trim() || "draft";
      const data = await post("/send", { collection: { ...S.current, name: /^[a-z][a-z0-9_]{0,49}$/.test(name) ? name : "draft" }, upto, environment: $("col-env").value });
      for (const ev of data.events) if (ev.event === "request") S.results[ev.step] = ev;
      const last = S.results[upto];
      setStatus(last?.passed ? "ok" : "error", last?.passed ? `Request ${upto} passed` : `Request ${upto} failed${last?.error ? `: ${last.error}` : ""}`);
    } finally {
      $("btn-send").disabled = false;
    }
    renderRequests(); renderResponse();
  }));
  $("pick-equals").addEventListener("click", guard(async () => {
    const ev = S.results[S.sel + 1];
    if (!ev?.response || ev.response.kind !== "json") throw new Error("Send the request first (JSON response needed)");
    const path = $("pick-path").value.trim();
    const value = jsonPath(ev.response.body, path);
    const a = value !== null && typeof value === "object"
      ? { type: "json_length", path, value: Array.isArray(value) ? value.length : Object.keys(value).length }
      : { type: "json_equals", path, value };
    req().assertions.push(a);
    renderAssertions(); markDirty(); renderRequests();
    flash(`Added: ${a.type} ${path}`, "success");
  }));
  $("pick-extract").addEventListener("click", guard(async () => {
    const path = $("pick-path").value.trim();
    if (!path) throw new Error("Enter a JSON path");
    const ev = S.results[S.sel + 1];
    if (ev?.response?.kind === "json") jsonPath(ev.response.body, path);
    const name = (path.split(/[.[\]"]+/).filter(Boolean).pop() || "value").replace(/\W/g, "_").replace(/^(\d)/, "_$1");
    req().extract.push({ var: name, source: "json", path });
    renderExtracts(); markDirty(); renderRequests();
    flash(`Use {{${name}}} in later requests`, "success");
  }));
  $("schema-save").addEventListener("click", guard(async () => {
    const ev = S.results[S.sel + 1];
    if (!ev?.response || ev.response.kind !== "json") throw new Error("Send the request first (JSON response needed)");
    const name = $("schema-name").value.trim();
    let data;
    try { data = await post("/schemas", { name, sample: ev.response.body }); } catch (e) {
      if (!/already exists/.test(e.message) || !confirm(`${e.message}. Replace it with the shape of this response?`)) throw e;
      data = await post("/schemas", { name, sample: ev.response.body, overwrite: true });
    }
    if (!req().assertions.some((a) => a.type === "schema" && a.value === data.name)) req().assertions.push({ type: "schema", path: "", value: data.name });
    await refreshState();
    renderAssertions(); markDirty(); renderRequests();
    flash(`Saved api/schemas/${data.name}.json and added a schema assertion`, "success");
  }));

  // ---------------------------------------------------------------- run / generate
  async function pollRun() {
    const data = await api(`/runs/${encodeURIComponent(S.runId)}`);
    renderRunDetail(data.events);
    for (const ev of data.events) if (ev.event === "request") S.results[ev.step] = ev;
    renderRequests(); renderResponse();
    if (data.run.status === "running") { S.runPoll = setTimeout(guard(pollRun), 1000); return; }
    setStatus(data.run.status === "passed" ? "ok" : "error", `Run ${data.run.status}`);
    await refreshState();
  }
  $("btn-run").addEventListener("click", guard(async () => {
    await ensureSaved();
    const data = await post(`/collections/${encodeURIComponent(S.savedName)}/run`, { environment: $("col-env").value });
    S.runId = data.run.run_id;
    clearTimeout(S.runPoll);
    setStatus("running", `Running ${S.savedName} on ${$("col-env").value}…`);
    showTab("runs");
    await refreshState();
    await pollRun();
  }));
  $("run-list").addEventListener("click", guard(async (event) => {
    const btn = event.target.closest("button[data-run]");
    if (!btn) return;
    const data = await api(`/runs/${encodeURIComponent(btn.dataset.run)}`);
    renderRunDetail(data.events);
  }));
  async function loadPytest() {
    await ensureSaved();
    const data = await api(`/collections/${encodeURIComponent(S.savedName)}/code?target=pytest`);
    $("pytest-view").textContent = data.files[0].content;
    $("pytest-path").textContent = data.files[0].path;
    showTab("pytest");
  }
  $("btn-pytest").addEventListener("click", guard(loadPytest));
  $("btn-pytest-write").addEventListener("click", guard(async () => {
    await ensureSaved();
    const data = await post(`/collections/${encodeURIComponent(S.savedName)}/generate`);
    await refreshState();
    flash(`Wrote ${data.path}`, "success");
    await loadPytest();
  }));
  $("btn-pytest-run").addEventListener("click", () => {
    const form = Object.assign(document.createElement("form"), { method: "post", action: `/p/${encodeURIComponent(project)}/api/run` });
    form.innerHTML = `<input name="target" value="tests/api/generated/test_${esc(S.savedName)}.py"><input name="environment" value="${esc($("col-env").value)}">`;
    document.body.appendChild(form);
    form.submit();
  });
  async function loadJava() {
    await ensureSaved();
    const data = await api(`/collections/${encodeURIComponent(S.savedName)}/code?target=java`);
    S.javaFiles = data.files;
    const testIndex = Math.max(0, data.files.findIndex((f) => f.path.includes("/tests/")));
    $("java-file").innerHTML = data.files.map((f, i) => `<option value="${i}" ${i === testIndex ? "selected" : ""}>${esc(f.path)}</option>`).join("");
    $("java-view").textContent = data.files[testIndex].content;
    showTab("java");
  }
  $("btn-java").addEventListener("click", guard(loadJava));
  $("java-file").addEventListener("change", () => { $("java-view").textContent = S.javaFiles[Number($("java-file").value)]?.content || ""; });
  const downloadZip = guard(async () => {
    await ensureSaved();
    window.location = `/api/p/${encodeURIComponent(project)}/api/collections/${encodeURIComponent(S.savedName)}/rest-assured.zip`;
  });
  $("btn-zip").addEventListener("click", downloadZip);
  $("btn-zip-2").addEventListener("click", downloadZip);

  // ---------------------------------------------------------------- tabs / boot
  function showTab(tab) {
    document.querySelectorAll("#ws-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".ws-panel").forEach((p) => { p.hidden = p.dataset.panel !== tab; });
  }
  $("ws-tabs").addEventListener("click", guard(async (event) => {
    const tab = event.target.closest("button[data-tab]")?.dataset.tab;
    if (!tab) return;
    if (tab === "pytest" && S.savedName) await loadPytest();
    else if (tab === "java" && S.savedName) await loadJava();
    else showTab(tab);
  }));
  window.addEventListener("beforeunload", (event) => { if (S.dirty) event.preventDefault(); });

  guard(async () => {
    await refreshState();
    renderCollection();
    const first = new URLSearchParams(location.search).get("collection");
    if (first) await openCollection(first);
  })();
})();
