/* AI Test Case Migrator - front-end (no external libraries, works offline) */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n, d = 0) => (n == null || isNaN(n) ? "-" : Number(n).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }));
const api = async (url, opt) => {
  const r = await fetch(url, opt);
  if (r.status === 401 && !url.startsWith("/api/auth/")) { showAuth(); throw new Error("Please sign in first."); }
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).error || m; } catch (e) {} throw new Error(m); }
  return r.json();
};
const toast = (msg) => { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 2600); };

const S = { me: null, status: null, runs: [], run: null, sel: null, src: "sample", uploads: [], job: null, tab: "zephyr" };
const LAYOUT = { A: "Xray export (standard)", B: "Legacy template", C: "Numbered list", D: "Single-cell steps" };

/* ------------------------------------------------------------------ navigation */
function go(page) {
  $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  history.replaceState(null, "", "#" + page);
  if (page === "results") renderResultsPage();
  if (page === "compare") renderCompare();
  if (page === "accuracy") renderAccuracy();
  if (page === "team") renderTeam();
  window.scrollTo(0, 0);
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-page],[data-goto]");
  if (b) go(b.dataset.page || b.dataset.goto);
});

/* ------------------------------------------------------------------ status */
async function loadStatus() {
  S.status = await api("/api/status");
  S.runs = S.status.runs;
  const ai = S.status.ai;
  const ok = ai.running && ai.model_ready;
  $("#side-ai").innerHTML = `<span class="dot ${ok ? "ok" : "bad"}"></span>${ok ? "AI ready: " + esc(ai.model) : esc(ai.running ? "Model not downloaded" : "Ollama not running")}`;
  renderOverview();
  renderDocList();
  renderRunWarn();
}

function aiBanner() {
  const ai = S.status.ai;
  if (ai.running && ai.model_ready)
    return `<div class="banner good"><b>AI ready</b><span>Model <code>${esc(ai.model)}</code> is loaded locally through Ollama. ${S.status.backend === "mock" ? "(TEST MODE: mock AI)" : ""}</span></div>`;
  if (!ai.running)
    return `<div class="banner bad"><div><b>Ollama is not running.</b> Open the <b>Ollama</b> app (Start menu), wait 10 seconds, then refresh this page.</div></div>`;
  return `<div class="banner bad"><div><b>AI model not downloaded.</b> Open Command Prompt and run <code>ollama pull ${esc(ai.model)}</code> (one time, about 5 GB).</div></div>`;
}

/* ------------------------------------------------------------------ overview */
function renderOverview() {
  $("#ov-status").innerHTML = aiBanner();
  const n = S.status.samples.reduce((a, s) => a + (s.test_cases || 0), 0);
  const aiRuns = S.runs.filter((r) => r.mode === "ai");
  const ai = aiRuns.find((r) => r.files >= S.status.samples.length && r.accuracy) || aiRuns[0];   // prefer the full sample run
  const k = (label, value, sub, cls = "") => `<div class="card kpi ${cls}"><div class="label">${label}</div><div class="value">${value}</div><div class="sub">${sub}</div></div>`;
  $("#ov-kpis").innerHTML =
    k("Sample documents", S.status.samples.length, "4 different layouts") +
    k("Test cases in sample set", fmt(n), "same scale as a real migration (500+)") +
    (ai
      ? k("AI run", fmt(ai.test_cases) + " cases", `${fmt(ai.duration_seconds / 60, 1)} min processing, ${ai.files} documents`, "good") +
        k("Accuracy (AI run)", ai.accuracy ? fmt(ai.accuracy.field_accuracy, 1) + "%" : "-", ai.accuracy ? "fields correct vs answer key" : "not sample data", ai.accuracy ? "good" : "")
      : k("Latest AI run", "-", "no run yet") + k("Accuracy", "-", "run the AI converter first"));
}

/* ------------------------------------------------------------------ convert */
function renderDocList() {
  const box = $("#doclist");
  if (box.dataset.ready) return;
  box.innerHTML = S.status.samples.map((s) =>
    `<label><input type="checkbox" class="doc-chk" value="${esc(s.name)}" checked>
      <span>${esc(s.name.replace(/\.docx$/, "").replace(/_/g, " "))}</span>
      <span class="lay ${s.layout}" title="${esc(s.layout_name)}">${s.layout}</span>
      <span class="muted small">${s.test_cases ?? ""}</span></label>`).join("");
  box.dataset.ready = 1;
  updateSelCount();
}
function selectedDocs() { return $$(".doc-chk").filter((c) => c.checked).map((c) => c.value); }
function updateSelCount() {
  const names = selectedDocs();
  const n = S.status.samples.filter((s) => names.includes(s.name)).reduce((a, s) => a + (s.test_cases || 0), 0);
  $("#sel-count").textContent = `${names.length} documents, ${n} test cases selected`;
}
$("#doclist").addEventListener("change", updateSelCount);
$("#chk-all").addEventListener("change", (e) => { $$(".doc-chk").forEach((c) => (c.checked = e.target.checked)); updateSelCount(); });
$("#src-seg").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  S.src = b.dataset.src;
  $$("#src-seg button").forEach((x) => x.classList.toggle("on", x === b));
  $("#src-sample").style.display = S.src === "sample" ? "" : "none";
  $("#src-upload").style.display = S.src === "upload" ? "" : "none";
});
const drop = $("#drop");
drop.addEventListener("click", () => $("#file-in").click());
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); uploadFiles(e.dataTransfer.files); });
$("#file-in").addEventListener("change", (e) => uploadFiles(e.target.files));
async function uploadFiles(files) {
  const fd = new FormData();
  [...files].forEach((f) => fd.append("files", f));
  try {
    const r = await api("/api/upload", { method: "POST", body: fd });
    S.uploads = S.uploads.concat(r.files);
    $("#up-list").innerHTML = S.uploads.map((f) => `<div class="row"><span class="pill brand">.docx</span>${esc(f.split(/[\\/]/).pop())}</div>`).join("");
    toast(`${r.files.length} file(s) uploaded`);
  } catch (err) { toast("Upload failed: " + err.message); }
}
function renderRunWarn() {
  const ai = S.status.ai;
  $("#run-ai-warn").innerHTML = ai.running && ai.model_ready ? "" : aiBanner() + "<div class='mt'></div>";
}
$("#btn-ai").addEventListener("click", () => startRun("ai"));
$("#btn-base").addEventListener("click", () => startRun("baseline"));
async function startRun(mode) {
  const body = { mode, source: S.src, files: S.src === "upload" ? S.uploads : selectedDocs() };
  if (!body.files.length) return toast("Select at least one document");
  $("#job-done").style.display = "none";
  try {
    S.job = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch (err) { return toast(err.message); }
  $("#btn-ai").disabled = $("#btn-base").disabled = true;
  $("#job-done").style.display = "none";
  $("#job-title").textContent = mode === "ai" ? "AI converter running..." : "Rule-based tool running...";
  pollJob();
}
async function pollJob() {
  const j = await api("/api/job/" + S.job.id);
  S.jobState = j.status;
  const pct = j.total ? (100 * j.done) / j.total : 2;
  $("#job-bar").style.width = pct + "%";
  $("#job-count").textContent = j.total ? `${j.done} / ${j.total} ${j.mode === "ai" ? "test cases" : "documents"}` : "";
  $("#job-time").textContent = `Elapsed ${fmtTime(j.elapsed)}`;
  $("#job-eta").textContent = j.eta != null ? `About ${fmtTime(j.eta)} left` : "";
  const log = $("#job-log");
  log.textContent = j.log.join("\n");
  log.scrollTop = log.scrollHeight;
  if (j.status === "running" || j.status === "queued") return setTimeout(pollJob, 1000);
  $("#btn-ai").disabled = $("#btn-base").disabled = false;
  if (j.status === "finished") {
    $("#job-bar").style.width = "100%";
    await loadStatus();
    S.pendingRun = j.run_id;
    $("#cmp-ai").innerHTML = ""; $("#cmp-base").innerHTML = ""; $("#acc-sel").innerHTML = "";   // show the newest run
    $("#job-title").textContent = j.mode === "ai" ? "AI conversion finished" : "Rule-based conversion finished";
    $("#job-done").style.display = "";
  } else {
    $("#job-title").textContent = "Failed: " + j.message;
    toast("Conversion failed: " + j.message);
  }
}
function fmtTime(s) {
  if (s == null) return "";
  s = Math.round(s);
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}

/* ------------------------------------------------------------------ results */
function runLabel(r) {
  return `${r.created} - ${r.mode === "ai" ? "AI" : "Rule-based"} - ${r.test_cases} cases (${r.files} docs)`;
}
async function renderResultsPage() {
  const sel = $("#run-sel");
  if (!S.runs.length) { $("#res-empty").style.display = ""; $("#res-body").style.display = "none"; return; }
  $("#res-empty").style.display = "none"; $("#res-body").style.display = "";
  const want = S.pendingRun || (S.run && S.run.summary.run_id) || (S.runs.find((r) => r.mode === "ai") || S.runs[0]).run_id;
  S.pendingRun = null;
  sel.innerHTML = S.runs.map((r) => `<option value="${r.run_id}" ${r.run_id === want ? "selected" : ""}>${esc(runLabel(r))}</option>`).join("");
  await loadRun(sel.value);
}
$("#run-sel").addEventListener("change", (e) => loadRun(e.target.value));
async function loadRun(id) {
  S.run = await api("/api/runs/" + id);
  S.sel = null;
  const docs = [...new Set(S.run.cases.map((c) => c.source_document))];
  $("#f-doc").innerHTML = `<option value="">All documents</option>` + docs.map((d) => `<option>${esc(d)}</option>`).join("");
  const codes = {};
  S.run.cases.forEach((c) => c.issues.forEach((i) => (codes[i.code] = (codes[i.code] || 0) + 1)));
  const L = S.status.issue_labels;
  $("#f-issue").innerHTML = `<option value="">All test cases</option><option value="__review">Needs review</option><option value="__clean">No issues</option>` +
    Object.keys(codes).sort().map((k) => `<option value="${k}">${esc(L[k] || k)} (${codes[k]})</option>`).join("");
  $("#dl-csv").href = `/api/runs/${id}/download/zephyr_import.csv`;
  $("#dl-xlsx").href = `/api/runs/${id}/download/review.xlsx`;
  renderRunKpis();
  renderCaseTable();
  $("#detail").innerHTML = `<div class="empty"><b>Select a test case</b>Click a row to see the original text and the converted result.</div>`;
}
function renderRunKpis() {
  const s = S.run.summary;
  const k = (label, value, sub, cls = "") => `<div class="card kpi ${cls}"><div class="label">${label}</div><div class="value">${value}</div><div class="sub">${sub}</div></div>`;
  $("#res-kpis").innerHTML =
    k("Test cases converted", fmt(s.test_cases), `${fmt(s.steps)} steps from ${s.files} documents`) +
    k("Ready to import", fmt(s.clean), "no issues found", "good") +
    k("Needs review", fmt(s.needs_review), ["flagged for a human check"].concat(s.ai_fixes_accepted ? [`${s.ai_fixes_accepted} fixed with AI`] : [], s.human_fixes ? [`${s.human_fixes} fixed by hand`] : []).join(" &middot; "), s.needs_review ? "warn" : "good") +
    k("Import errors", fmt(s.blocking_errors), "would fail in Zephyr", s.blocking_errors ? "bad" : "good") +
    k("Processing time", fmtTime(s.duration_seconds), s.mode === "ai" ? `${fmt(s.seconds_per_case, 1)} s per case, ${s.self_corrections} self-corrections` : "rule-based");
  $("#res-meta").textContent = `${s.mode_label} | model: ${s.model} | ${s.created}` + (s.run_by ? ` | converted by ${s.run_by} (${s.run_by_staff_id})` : "");
}
["#f-issue", "#f-doc", "#f-text"].forEach((id) => $(id).addEventListener("input", renderCaseTable));
function filteredCases() {
  const iss = $("#f-issue").value, doc = $("#f-doc").value, q = $("#f-text").value.toLowerCase();
  return S.run.cases.map((c, i) => [c, i]).filter(([c]) => {
    if (doc && c.source_document !== doc) return false;
    if (q && !(c.name.toLowerCase().includes(q) || (c.source_key || "").toLowerCase().includes(q))) return false;
    const review = c.issues.some((i) => i.severity !== "info");
    if (iss === "__review") return review;
    if (iss === "__clean") return !review;
    if (iss) return c.issues.some((i) => i.code === iss);
    return true;
  });
}
function checkPill(c) {
  if (c.issues.some((i) => i.severity === "error")) return `<span class="pill bad">Error</span>`;
  if (c.issues.some((i) => i.severity === "warning")) return `<span class="pill warn">Review</span>`;
  if (c.reviewed) return `<span class="pill brand">Reviewed</span>`;
  return `<span class="pill good">OK</span>`;
}
function renderCaseTable() {
  const rows = filteredCases();
  $("#case-table tbody").innerHTML = rows.slice(0, 800).map(([c, i]) =>
    `<tr class="click ${S.sel === i ? "sel" : ""}" data-i="${i}"><td class="small">${esc(c.source_key || "-")}</td><td>${esc(c.name || "(no name)")}</td>
     <td class="num">${c.steps.length}</td><td>${esc(c.priority)}${c.priority_source === "ai_suggestion" ? ' <span class="pill info" title="Suggested by AI">AI</span>' : ""}</td><td>${checkPill(c)}</td></tr>`).join("");
  $("#case-count").textContent = `${rows.length} of ${S.run.cases.length} test cases shown`;
}
$("#case-table").addEventListener("click", (e) => {
  const tr = e.target.closest("tr[data-i]"); if (!tr) return;
  S.sel = +tr.dataset.i;
  $$("#case-table tr.sel").forEach((x) => x.classList.remove("sel"));
  tr.classList.add("sel");
  renderDetail();
});

function renderDetail() {
  const c = S.run.cases[S.sel];
  const L = S.status.issue_labels;
  const issues = c.issues.length
    ? c.issues.map((i) => `<div class="issue"><span class="pill ${i.severity === "error" ? "bad" : i.severity === "warning" ? "warn" : "info"}">${esc(L[i.code] || i.code)}</span><span style="flex:1">${esc(i.message)}</span>${
        ["vague_step", "missing_expected"].includes(i.code) && i.step && i.severity === "warning" && S.run.summary.mode === "ai"
          ? `<button class="btn ai-fix" data-step="${i.step}" data-problem="${i.code}">&#10024; Suggest fix</button>` : ""}</div>
        <div class="fix-box" id="fix-${i.code}-${i.step}" hidden></div>`).join("")
    : `<div class="issue"><span class="pill good">OK</span><span>No issues found. Ready to import.</span></div>`;
  $("#detail").innerHTML = `
    <div class="row"><span class="pill brand">${esc(c.source_key || "no key")}</span><span class="small muted">${esc(c.source_document)}</span>
      <span class="spacer"></span><span class="small muted">${c.method === "ai" ? `AI - ${c.attempts} attempt(s) - ${c.seconds}s` : "rule-based"}</span></div>
    <h2 style="margin:8px 0 6px">${esc(c.name || "(no name)")}</h2>
    <div>${issues}</div>
    ${(c.fix_log || []).length ? `<details class="fix-log" open><summary>Fix history (${c.fix_log.length})</summary>${c.fix_log.slice().reverse().map(fixRow).join("")}</details>` : ""}
    <div class="tabs mt">${["zephyr:Zephyr preview", "side:Original vs converted", "edit:Edit"].map((t) => { const [k, v] = t.split(":"); return `<button data-tab="${k}" class="${S.tab === k ? "on" : ""}">${v}</button>`; }).join("")}</div>
    <div id="tab-body"></div>`;
  $$("#detail .tabs button").forEach((b) => b.addEventListener("click", () => { S.tab = b.dataset.tab; renderDetail(); }));
  $$("#detail .ai-fix").forEach((b) => b.addEventListener("click", () => suggestFix(b)));
  const flagged = new Set(c.issues.filter((i) => i.step).map((i) => i.step));
  const body = $("#tab-body");
  if (S.tab === "zephyr") {
    body.innerHTML = `<div class="zephyr"><div class="zh"><div class="k">Zephyr Scale - Test case (import preview)</div><div class="n">${esc(c.name)}</div></div>
      <div class="zb"><div class="zmeta">
        <div><span>Status</span>${esc(c.status)}</div><div><span>Priority</span>${esc(c.priority)}</div><div><span>Component</span>${esc(c.component || "-")}</div>
        <div><span>Folder</span>${esc(c.folder || "-")}</div><div><span>Labels</span>${esc(c.labels.join(", ") || "-")}</div><div><span>Coverage</span>${esc(c.coverage.join(", ") || "-")}</div></div>
        <div class="zsec">Objective</div><div class="small">${esc(c.objective || "-")}</div>
        <div class="zsec">Precondition</div><div class="small">${esc(c.precondition || "-")}</div>
        <div class="zsec">Test script (step-by-step)</div>
        ${c.steps.map((s, i) => `<div class="zstep" ${flagged.has(i + 1) ? 'style="background:var(--warn-bg)"' : ""}><div class="i">${i + 1}</div>
          <div><small>Step</small>${esc(s.action)}${s.test_data ? `<div class="muted small">Test data: ${esc(s.test_data)}</div>` : ""}</div>
          <div><small>Expected result</small>${s.expected_result ? esc(s.expected_result) : '<span style="color:var(--bad)">(missing)</span>'}</div></div>`).join("")}
      </div></div>`;
  } else if (S.tab === "side") {
    body.innerHTML = `<h3>Original text from the Word document</h3><div class="source">${esc(c.source_text || "(not stored)")}</div>
      <h3 class="mt">Converted fields</h3>
      <dl class="fields"><dt>Name</dt><dd>${esc(c.name)}</dd><dt>Objective</dt><dd>${esc(c.objective)}</dd><dt>Precondition</dt><dd>${esc(c.precondition)}</dd>
      <dt>Priority</dt><dd>${esc(c.priority)} <span class="muted small">(written: "${esc(c.priority_as_written || "-")}", source: ${esc(c.priority_source)})</span></dd>
      <dt>Status</dt><dd>${esc(c.status)} <span class="muted small">(written: "${esc(c.status_as_written || "-")}")</span></dd>
      <dt>Component</dt><dd>${esc(c.component)}</dd><dt>Folder</dt><dd>${esc(c.folder)}</dd><dt>Labels</dt><dd>${esc(c.labels.join(", "))}</dd><dt>Coverage</dt><dd>${esc(c.coverage.join(", "))}</dd></dl>
      <table class="steps"><tr><th>#</th><th>Action</th><th>Test data</th><th>Expected result</th></tr>
      ${c.steps.map((s, i) => `<tr><td>${i + 1}</td><td class="${flagged.has(i + 1) ? "flag" : ""}">${esc(s.action)}</td><td>${esc(s.test_data)}</td><td class="${!s.expected_result ? "flag" : ""}">${esc(s.expected_result)}</td></tr>`).join("")}</table>`;
  } else {
    const opt = (list, v) => list.map((x) => `<option ${x === v ? "selected" : ""}>${x}</option>`).join("");
    body.innerHTML = `<div class="edit">
      <label>Name</label><input id="e-name" value="${esc(c.name)}">
      <div class="grid g3"><div><label>Priority</label><select id="e-priority">${opt(["High", "Normal", "Low"], c.priority)}</select></div>
        <div><label>Status</label><select id="e-status">${opt(["Draft", "Approved", "Deprecated"], c.status)}</select></div>
        <div><label>Component</label><input id="e-component" value="${esc(c.component)}"></div></div>
      <div class="grid g3"><div><label>Folder</label><input id="e-folder" value="${esc(c.folder)}"></div>
        <div><label>Labels (comma separated)</label><input id="e-labels" value="${esc(c.labels.join(", "))}"></div>
        <div><label>Coverage (comma separated)</label><input id="e-coverage" value="${esc(c.coverage.join(", "))}"></div></div>
      <label>Objective</label><textarea id="e-objective">${esc(c.objective)}</textarea>
      <label>Precondition</label><textarea id="e-precondition">${esc(c.precondition)}</textarea>
      <label>Steps (leave the action empty to delete a step)</label>
      <table class="steps" id="e-steps"><tr><th>#</th><th>Action</th><th>Test data</th><th>Expected result</th></tr>
      ${c.steps.concat([{ action: "", test_data: "", expected_result: "" }]).map((s, i) => `<tr><td>${i + 1}</td><td><textarea data-f="action">${esc(s.action)}</textarea></td><td><textarea data-f="test_data">${esc(s.test_data)}</textarea></td><td><textarea data-f="expected_result">${esc(s.expected_result)}</textarea></td></tr>`).join("")}</table>
      <div class="row mt"><button class="btn primary" id="e-save">Save &amp; mark as reviewed</button><span class="small muted">The Zephyr CSV and Excel files are updated automatically.</span></div></div>`;
    $("#e-save").addEventListener("click", saveEdit);
  }
}
/* ------------------------------------------------------------------ people */
const initials = (n) => String(n || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
const whoChip = (name, staff, role) => name
  ? `<span class="who"><span class="avatar sm">${esc(initials(name))}</span><span><b>${esc(name)}</b> &middot; ${esc(staff)} &middot; ${esc(role)}</span></span>`
  : `<span class="who muted">(person not recorded)</span>`;
function fixRow(f) {
  const kind = f.fixed_by.startsWith("AI") ? ["brand", "&#10024; AI fix"] : f.fixed_by.includes("Edit") ? ["info", "&#9998; Edit"] : ["good", "&#9997; Manual fix"];
  const body = f.step
    ? `<b>Step ${f.step}</b> &middot; ${esc(f.time)}<br><span class="muted">Before:</span> ${esc(f.before_action)} &rarr; ${esc(f.before_expected || "(missing)")}<br><span class="muted">After:</span> ${esc(f.after_action)} &rarr; ${esc(f.after_expected)}`
    : `<b>Test case edited</b> &middot; ${esc(f.time)}<br>${esc(f.after_action)}`;
  return `<div class="fl-row"><span class="pill ${kind[0]}">${kind[1]}</span><div class="small" style="flex:1">${body}
    <div class="fl-who">${f.fixed_by.startsWith("AI") ? '<span class="muted">Accepted by</span> ' : '<span class="muted">Done by</span> '}${whoChip(f.user, f.staff_id, f.role)}</div></div></div>`;
}

/* ------------------------------------------------------------------ sign in */
let authWaiters = [];
function setMe(u) {
  S.me = u;
  $("#me").hidden = !u;
  if (!u) return;
  $("#me-av").textContent = initials(u.full_name);
  $("#me-name").textContent = u.full_name;
  $("#me-sub").textContent = `${u.role} · ${u.staff_id}`;
}
async function authInfo() {
  const a = await api("/api/auth/me");
  const pct = Math.min(100, 100 * a.accounts_used / a.max_accounts);
  $("#seat-txt").textContent = `${a.accounts_used} of ${a.max_accounts}`;
  $("#seat-bar").style.width = pct + "%";
  $("#seat-bar").classList.toggle("full", a.accounts_used >= a.max_accounts);
  if (!$("#r-role").options.length)
    $("#r-role").innerHTML = `<option value="">Choose...</option>` + a.roles.map((r) => `<option>${esc(r)}</option>`).join("");
  const full = a.accounts_used >= a.max_accounts;
  $("#r-note").innerHTML = full
    ? `<span style="color:var(--bad)">All ${a.max_accounts} accounts are used. Ask the admin to remove one on the Team page.</span>`
    : `${a.max_accounts - a.accounts_used} of ${a.max_accounts} accounts left.${a.accounts_used === 0 ? " The first account becomes the admin." : ""}`;
  $("#r-btn").disabled = full;
  return a;
}
function authTab(which) {
  $$(".auth-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.auth === which));
  $("#f-login").hidden = which !== "login";
  $("#f-register").hidden = which !== "register";
  $("#l-err").textContent = ""; $("#r-err").textContent = "";
  setTimeout(() => (which === "login" ? $("#l-user") : $("#r-name")).focus(), 30);
}
function showAuth() {
  if (!$("#auth").hidden) return new Promise((r) => authWaiters.push(r));
  setMe(null);
  $("#auth").hidden = false;
  authInfo().then((a) => authTab(a.accounts_used === 0 ? "register" : "login")).catch(() => {});
  return new Promise((r) => authWaiters.push(r));
}
async function signedIn(u) {
  setMe(u);
  $("#auth").hidden = true;
  $("#f-login").reset(); $("#f-register").reset();
  toast(`Welcome, ${u.full_name}`);
  const w = authWaiters; authWaiters = [];
  w.forEach((r) => r(u));
  if (S.status) { await loadStatus(); const page = location.hash.replace("#", "") || "overview"; go($("#page-" + page) ? page : "overview"); }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-auth]"); if (b) { e.preventDefault(); authTab(b.dataset.auth); }
  const eye = e.target.closest(".pw-eye");
  if (eye) { const i = eye.previousElementSibling; i.type = i.type === "password" ? "text" : "password"; eye.textContent = i.type === "password" ? "Show" : "Hide"; }
});
$("#f-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#l-err").textContent = "";
  try {
    const r = await api("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: $("#l-user").value, password: $("#l-pass").value }) });
    signedIn(r.user);
  } catch (err) { $("#l-err").textContent = err.message; $("#l-pass").select(); }
});
$("#f-register").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#r-err").textContent = "";
  try {
    const r = await api("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_name: $("#r-name").value, staff_id: $("#r-staff").value, role: $("#r-role").value,
        username: $("#r-user").value, password: $("#r-pass").value, confirm: $("#r-pass2").value }) });
    signedIn(r.user);
  } catch (err) { $("#r-err").textContent = err.message; authInfo().catch(() => {}); }
});
$("#btn-logout").addEventListener("click", async () => {
  if (jobRunning() && !confirm("A conversion is still running. It will continue in the background. Sign out anyway?")) return;
  try { await api("/api/auth/logout", { method: "POST" }); } catch (e) {}
  S.run = null; S.sel = null;
  toast("Signed out");
  showAuth();
});

/* ------------------------------------------------------------------ team & activity */
const ACT_TAG = (a) => /fix/i.test(a) ? (/manual/i.test(a) ? "man" : "fix") : /conversion/i.test(a) ? "run" : /failed|removed|deleted/i.test(a) ? "bad" : "";
async function renderTeam() {
  const d = await api("/api/team");
  const isAdmin = S.me && S.me.admin;
  $("#team-body").innerHTML = `
    <div class="grid g4">
      <div class="card kpi"><div class="label">Accounts</div><div class="value">${d.users.length} <span class="muted" style="font-size:18px">/ ${d.max_accounts}</span></div><div class="sub">demo limit: ${d.max_accounts} people</div></div>
      <div class="card kpi"><div class="label">AI fixes accepted</div><div class="value">${d.activity.filter((a) => a.action === "Accepted AI fix").length}</div><div class="sub">accepted by a reviewer</div></div>
      <div class="card kpi"><div class="label">Manual fixes</div><div class="value">${d.activity.filter((a) => a.action === "Manual fix").length}</div><div class="sub">written by a reviewer</div></div>
      <div class="card kpi"><div class="label">Conversions</div><div class="value">${d.activity.filter((a) => a.action === "Started conversion").length}</div><div class="sub">started from this app</div></div>
    </div>
    <div class="grid g2 mt" style="align-items:start">
      <div class="card"><h2>People</h2>
        <table class="t"><tr><th>Name</th><th>Staff ID</th><th>Role</th><th>Last sign-in</th>${isAdmin ? "<th></th>" : ""}</tr>
        ${d.users.map((u) => `<tr><td><span class="who"><span class="avatar sm">${esc(initials(u.full_name))}</span><b>${esc(u.full_name)}</b>${u.admin ? '<span class="badge-admin">Admin</span>' : ""}${S.me && u.username === S.me.username ? '<span class="badge-admin" style="background:var(--good-bg);color:var(--good)">You</span>' : ""}</span>
          <div class="small muted" style="margin-left:32px">@${esc(u.username)} &middot; since ${esc(u.created)}</div></td>
          <td>${esc(u.staff_id)}</td><td>${esc(u.role)}</td><td class="small">${esc(u.last_sign_in || "-")}</td>
          ${isAdmin ? `<td>${u.username === S.me.username ? "" : `<button class="btn small-btn" data-del="${esc(u.username)}">Remove</button>`}</td>` : ""}</tr>`).join("")}</table>
        <p class="small muted mt" style="margin-bottom:0">Saved in <code>users.txt</code> in the app folder. Passwords are stored only as a secure hash.${isAdmin ? "" : " Only the admin can remove accounts."}</p></div>
      <div class="card"><h2>Activity log</h2>
        <div class="table-wrap" style="max-height:520px">${d.activity.length ? d.activity.map((a) => `<div class="act-row"><span class="small muted">${esc(a.time)}</span>
          <div><span class="act-tag ${ACT_TAG(a.action)}">${esc(a.action)}</span><b>${esc(a.who.split(" (")[0])}</b> <span class="small muted">${esc(a.who.includes("(") ? "(" + a.who.split(" (")[1] : "")}</span>
          ${a.detail ? `<div class="small muted">${esc(a.detail)}</div>` : ""}</div></div>`).join("") : '<div class="muted">No activity yet.</div>'}</div>
        <p class="small muted mt" style="margin-bottom:0">Saved in <code>activity_log.txt</code> in the app folder.</p></div>
    </div>`;
  $$("#team-body [data-del]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(`Remove the account "${b.dataset.del}"? This person will not be able to sign in any more. Their past actions stay in the log.`)) return;
    try { await api(`/api/team/${encodeURIComponent(b.dataset.del)}`, { method: "DELETE" }); toast("Account removed"); renderTeam(); }
    catch (err) { toast(err.message); }
  }));
}

/* ------------------------------------------------------------------ AI Fix Assistant */
const PROBLEM_TEXT = { vague_step: "vague step", missing_expected: "missing expected result" };
function resetFixBtn(btn) { btn.disabled = false; btn.innerHTML = "&#10024; Suggest fix"; }
function originalBlock(o) {
  return `<div class="fix-col before"><div class="fix-label">Now</div>
    <div><small>Step</small>${esc(o.action)}</div>
    <div><small>Expected result</small>${o.expected_result ? esc(o.expected_result) : '<span style="color:var(--bad)">(missing)</span>'}</div></div>`;
}
async function suggestFix(btn) {
  const step = +btn.dataset.step, problem = btn.dataset.problem;
  const box = $(`#fix-${problem}-${step}`);
  btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> AI is thinking...';
  box.hidden = false; box.innerHTML = '<div class="muted small">The AI is reading the whole test case and writing a clearer version of this step...</div>';
  let r;
  try {
    r = await api(`/api/runs/${S.run.summary.run_id}/case/${S.sel}/suggest`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ step, problem }) });
  } catch (err) {
    box.innerHTML = `<div class="banner bad">${esc(err.message)}</div>
      <div class="row mt"><button class="btn" id="fx-self">&#9997; Fix it myself</button><button class="btn" id="fx-cancel">Cancel</button></div>`;
    $("#fx-self").onclick = () => manualFix(btn, box, step, problem, { action: S.run.cases[S.sel].steps[step - 1].action, expected_result: S.run.cases[S.sel].steps[step - 1].expected_result });
    $("#fx-cancel").onclick = () => { box.hidden = true; resetFixBtn(btn); };
    return;
  }
  btn.innerHTML = "&#10024; Suggestion ready";
  box.innerHTML = `
    <div class="fix-head">&#10024; AI suggestion for step ${step}</div>
    <div class="fix-grid">${originalBlock(r.original)}
      <div class="fix-col after"><div class="fix-label">Suggested</div>
        <div><small>Step</small><textarea id="fx-a">${esc(r.action)}</textarea></div>
        <div><small>Expected result</small><textarea id="fx-e">${esc(r.expected_result)}</textarea></div></div>
    </div>
    <div class="small muted" style="margin:8px 0">${esc(r.explanation)} You can edit the suggestion before accepting.</div>
    <div class="row"><button class="btn primary" id="fx-ok">Accept fix</button><button class="btn" id="fx-no">Reject</button></div>`;
  $("#fx-ok").onclick = () => applyFix(step, problem, "ai", $("#fx-a").value, $("#fx-e").value);
  $("#fx-no").onclick = () => rejectChoice(btn, box, step, problem, r.original);
}
function rejectChoice(btn, box, step, problem, original) {
  btn.innerHTML = "Suggestion rejected";
  box.innerHTML = `
    <div class="fix-head">You rejected the AI suggestion for step ${step}. What do you want to do?</div>
    <div class="choice-grid">
      <button class="choice" id="fx-self"><b>&#9997; Fix it myself</b><span>Write the correct step and expected result by hand.</span></button>
      <button class="choice" id="fx-again"><b>&#8635; Ask AI again</b><span>Get a different suggestion.</span></button>
      <button class="choice" id="fx-cancel"><b>&#10005; Cancel</b><span>Keep the step as it is. It stays flagged for review.</span></button>
    </div>`;
  $("#fx-self").onclick = () => manualFix(btn, box, step, problem, original);
  $("#fx-again").onclick = () => suggestFix(btn);
  $("#fx-cancel").onclick = () => { box.hidden = true; resetFixBtn(btn); toast("Cancelled - nothing changed"); };
}
function manualFix(btn, box, step, problem, original) {
  btn.innerHTML = "&#9997; Manual fix";
  box.innerHTML = `
    <div class="fix-head">&#9997; Your fix for step ${step} <span class="muted small" style="font-weight:400">(${PROBLEM_TEXT[problem] || problem})</span></div>
    <div class="fix-grid">${originalBlock(original)}
      <div class="fix-col after manual"><div class="fix-label">Your correction</div>
        <div><small>Step</small><textarea id="fx-a" placeholder="e.g. Press the power button for 5 seconds.">${esc(original.action)}</textarea></div>
        <div><small>Expected result</small><textarea id="fx-e" placeholder="e.g. The unit shuts down within 10 seconds and the LED turns off.">${esc(original.expected_result)}</textarea></div></div>
    </div>
    <div class="small muted" style="margin:8px 0">Write one clear action a tester can repeat, and a result they can check.</div>
    <div id="fx-err"></div>
    <div class="row"><button class="btn primary" id="fx-save">Save my fix</button><button class="btn" id="fx-cancel">Cancel</button></div>`;
  $("#fx-a").focus();
  ["#fx-a", "#fx-e"].forEach((id) => $(id).addEventListener("input", () => ($("#fx-err").innerHTML = "")));
  $("#fx-save").onclick = () => {
    const a = $("#fx-a").value.trim(), e = $("#fx-e").value.trim();
    const err = !a ? "The step cannot be empty." : !e ? "Please write the expected result." :
      (a === original.action.trim() && e === (original.expected_result || "").trim()) ? "Nothing changed yet. Edit the step or the expected result first." : "";
    if (err) { $("#fx-err").innerHTML = `<div class="banner bad" style="margin-bottom:8px">${err}</div>`; return; }
    applyFix(step, problem, "human", a, e);
  };
  $("#fx-cancel").onclick = () => { box.hidden = true; resetFixBtn(btn); toast("Cancelled - nothing changed"); };
}
async function applyFix(step, problem, by, action, expected) {
  const c = S.run.cases[S.sel];
  const steps = c.steps.map((s, i) => i === step - 1 ? { ...s, action, expected_result: expected } : s);
  try {
    const res = await api(`/api/runs/${S.run.summary.run_id}/case/${S.sel}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ steps, fix_by: by, fix_step: step, problem }) });
    S.run.cases[S.sel] = res.case; Object.assign(S.run.summary, res.summary);
    renderRunKpis(); renderCaseTable(); S.tab = "zephyr"; renderDetail();
    const still = res.case.issues.some((i) => i.code === problem && i.step === step);
    toast(still ? `Saved, but step ${step} is still flagged (${PROBLEM_TEXT[problem]}). Try a more specific wording.`
      : (by === "ai" ? "AI fix accepted. The Zephyr file is updated." : "Your fix is saved. The Zephyr file is updated."));
  } catch (err) { toast("Save failed: " + err.message); }
}

async function saveEdit() {
  const steps = $$("#e-steps tr").slice(1).map((tr) => {
    const o = {}; $$("textarea", tr).forEach((t) => (o[t.dataset.f] = t.value)); return o;
  });
  const body = { steps };
  ["name", "priority", "status", "component", "folder", "labels", "coverage", "objective", "precondition"].forEach((k) => (body[k] = $("#e-" + k).value));
  try {
    const r = await api(`/api/runs/${S.run.summary.run_id}/case/${S.sel}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    S.run.cases[S.sel] = r.case;
    Object.assign(S.run.summary, r.summary);
    renderRunKpis(); renderCaseTable(); S.tab = "zephyr"; renderDetail();
    toast("Saved. Export files updated.");
  } catch (err) { toast("Save failed: " + err.message); }
}

/* ------------------------------------------------------------------ compare */
const covers = (b, a) => (a.file_names || []).every((f) => (b.file_names || []).includes(f));
async function renderCompare(ev) {
  const ais = S.runs.filter((r) => r.mode === "ai");
  if (!ais.length) { $("#cmp-body").innerHTML = `<div class="card empty"><b>No AI run yet</b>Run the AI converter on the sample set first (Step 2).</div>`; return; }
  const aiSel = $("#cmp-ai"), bSel = $("#cmp-base");
  const curA = aiSel.value && ais.find((r) => r.run_id === aiSel.value) ? aiSel.value : ais[0].run_id;
  const aRun = ais.find((r) => r.run_id === curA);
  const bases = S.runs.filter((r) => r.mode === "baseline" && covers(r, aRun));
  const keepB = ev && ev.target === bSel && bases.find((r) => r.run_id === bSel.value);
  const curB = keepB ? bSel.value : (bases[0] || {}).run_id;
  aiSel.innerHTML = ais.map((r) => `<option value="${r.run_id}" ${r.run_id === curA ? "selected" : ""}>${esc(runLabel(r))}</option>`).join("");
  bSel.innerHTML = bases.length ? bases.map((r) => `<option value="${r.run_id}" ${r.run_id === curB ? "selected" : ""}>${esc(runLabel(r))}</option>`).join("") : `<option value="">(none for these documents)</option>`;
  aiSel.onchange = bSel.onchange = renderCompare;
  const C = await api(`/api/compare?ai=${curA}&base=${curB || ""}`);
  const A = C.ai, B = C.base;
  const needBase = !B ? `<div class="banner info" style="align-items:center;margin-bottom:16px"><div>The rule-based tool has not been run on the same ${aRun.files} documents yet.</div><span class="spacer"></span>
      ${aRun.accuracy ? `<button class="btn primary" id="cmp-run-base">Run rule-based tool on these documents</button>` : `<span class="small">Upload the same files in Step 2 and run the rule-based tool.</span>`}</div>` : "";
  const k = S.status.reference;
  const sa = A.summary;
  const nCases = sa.accuracy ? sa.accuracy.test_cases_expected : sa.test_cases;
  const scale = nCases / 500;
  const manual = k.manual_minutes * scale, rule = k.rule_tool_minutes * scale;
  const aiProc = sa.duration_seconds / 60, aiReview = sa.needs_review * k.review_minutes_per_case, aiTotal = aiProc + aiReview;
  const pct = (before, after) => { const v = Math.round(100 * (1 - after / before)); return (v === 0 ? 0 : v) + "%"; };   // no "-0%"
  let ruleMixed = null;
  if (B && B.evaluation && A.evaluation) {
    const skipped = B.evaluation.test_cases_expected - B.evaluation.test_cases_found;
    if (skipped > 0) ruleMixed = B.summary.duration_seconds / 60 + skipped * (k.manual_minutes / 500);
  }
  const maxT = manual;
  const bar = (label, v, cls, txt) => `<div class="bar"><span>${label}</span><div class="track"><div class="fill ${cls}" style="width:${Math.max(0.4, (100 * v) / maxT)}%"></div></div><span class="v">${txt}</span></div>`;
  const evA = A.evaluation, evB = B && B.evaluation;
  const layoutRows = evA ? Object.keys(evA.per_layout).sort().map((l) => {
    const a = evA.per_layout[l], b = evB ? evB.per_layout[l] : null;
    return `<tr><td><span class="lay ${l}">${l}</span> ${LAYOUT[l]}</td><td class="num">${a.total}</td><td class="num">${b ? b.perfect : "-"}</td><td class="num">${a.perfect}</td></tr>`;
  }).join("") : "";
  const qA = sa.issue_counts || {};
  const qRow = (label, code) => `<tr><td>${label}</td><td class="num">0</td><td class="num">${qA[code] || 0}</td></tr>`;
  $("#cmp-body").innerHTML = `
    <div class="grid g3">
      <div class="card kpi good"><div class="label">Time reduction vs manual work</div><div class="big-claim">${pct(manual, aiTotal)}</div><div class="sub">${fmt(manual)} min &rarr; ${fmt(aiTotal, 0)} min incl. human review</div></div>
      <div class="card kpi good"><div class="label">Time reduction vs rule-based tool (reference figure)</div><div class="big-claim">${pct(rule, aiTotal)}</div><div class="sub">${fmt(rule)} min &rarr; ${fmt(aiTotal, 0)} min</div></div>
      <div class="card kpi ${evA ? "good" : ""}"><div class="label">Test cases converted correctly</div><div class="big-claim">${evA ? fmt(evA.perfect_rate, 1) + "%" : "-"}</div><div class="sub">${evA ? `rule-based tool: ${evB ? fmt(evB.perfect_rate, 1) + "%" : "run it to compare"}` : "accuracy available on the sample set"}</div></div>
    </div>
    <div class="card mt">
      <h2>CTQ - Test case conversion time (${fmt(nCases)} test cases)</h2>
      <table class="ctq"><tr><th>Method</th><th>How</th><th style="text-align:right">Minutes / task</th><th style="text-align:right">% improved vs manual</th></tr>
        <tr><td><b>Manual</b></td><td>Copy Word content into Excel by hand (reference figure)</td><td class="num">${fmt(manual)}</td><td class="num">-</td></tr>
        <tr><td><b>Rule-based tool</b></td><td>Earlier docx-to-Excel tool (reference figure, standard Xray layout)</td><td class="num">${fmt(rule)}</td><td class="num">${pct(manual, rule)}</td></tr>
        ${ruleMixed != null ? `<tr><td><b>Rule-based tool, mixed layouts</b></td><td>Measured here: tool time + manual conversion of the ${evB.test_cases_expected - evB.test_cases_found} skipped test cases</td><td class="num">${fmt(ruleMixed)}</td><td class="num">${pct(manual, ruleMixed)}</td></tr>` : ""}
        <tr class="after"><td><b>AI converter</b></td><td>Measured: ${fmt(aiProc, 1)} min AI processing + ${fmt(aiReview, 0)} min human review of ${sa.needs_review} flagged cases (${k.review_minutes_per_case} min each)</td><td class="num">${fmt(aiTotal, 0)}</td><td class="num">${pct(manual, aiTotal)}</td></tr>
      </table>
      <div class="bars mt">
        ${bar("Manual", manual, "", fmt(manual) + " min")}
        ${bar("Rule-based tool", rule, "", fmt(rule) + " min")}
        ${ruleMixed != null ? bar("Rule-based, mixed layouts", ruleMixed, "", fmt(ruleMixed) + " min") : ""}
        ${bar("AI converter", aiTotal, "ai", fmt(aiTotal, 0) + " min")}
      </div>
      <p class="small muted mt">Manual and rule-based figures are reference values from an earlier improvement project (500+ test cases), scaled to ${fmt(nCases)} test cases. AI figures are measured on this laptop.</p>
    </div>
    <div class="grid g2 mt">
      <div class="card"><h2>Test cases converted correctly, by document layout</h2>
        ${evA ? `<table class="t"><tr><th>Layout</th><th class="num">Test cases</th><th class="num">Rule-based</th><th class="num">AI</th></tr>${layoutRows}
        <tr><td><b>Total</b></td><td class="num"><b>${evA.test_cases_expected}</b></td><td class="num"><b>${evB ? evB.test_cases_perfect : "-"}</b></td><td class="num"><b>${evA.test_cases_perfect}</b></td></tr></table>` : `<div class="muted">Accuracy is available when the sample set is used.</div>`}
      </div>
      <div class="card"><h2>Quality problems found before import</h2>
        <table class="t"><tr><th>Problem</th><th class="num">Rule-based</th><th class="num">AI</th></tr>
        ${qRow("Missing expected result", "missing_expected")}${qRow("Vague step", "vague_step")}${qRow("Duplicate test case", "duplicate")}${qRow("Priority missing (AI suggested)", "priority_suggested")}</table>
        <p class="small muted mt" style="margin-bottom:0">The rule-based tool copies problems straight into Zephyr. The AI converter flags them for review first.</p>
      </div>
    </div>`;
  if (needBase) {
    $("#cmp-body").insertAdjacentHTML("afterbegin", needBase);
    if ($("#cmp-run-base")) $("#cmp-run-base").onclick = async () => {
      S.job = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode: "baseline", source: "sample", files: aRun.file_names }) });
      go("convert"); $("#job-title").textContent = "Rule-based tool running..."; $("#job-done").style.display = "none"; pollJob();
    };
  }
}

/* ------------------------------------------------------------------ accuracy */
async function renderAccuracy() {
  const runs = S.runs.filter((r) => r.accuracy);
  if (!runs.length) { $("#acc-body").innerHTML = `<div class="card empty"><b>No run on the sample set yet</b>Run a conversion on the sample documents first.</div>`; $("#acc-sel").innerHTML = ""; return; }
  const sel = $("#acc-sel");
  const cur = sel.value && runs.find((r) => r.run_id === sel.value) ? sel.value : (runs.find((r) => r.mode === "ai") || runs[0]).run_id;
  sel.innerHTML = runs.map((r) => `<option value="${r.run_id}" ${r.run_id === cur ? "selected" : ""}>${esc(runLabel(r))}</option>`).join("");
  sel.onchange = renderAccuracy;
  const R = await api("/api/runs/" + cur);
  const ev = R.evaluation;
  const k = (label, value, sub, cls = "") => `<div class="card kpi ${cls}"><div class="label">${label}</div><div class="value">${value}</div><div class="sub">${sub}</div></div>`;
  const cls = (v) => (v >= 98 ? "good" : v >= 90 ? "warn" : "bad");
  const fieldBars = Object.entries(ev.fields).map(([f, v]) => `<div class="bar"><span>${esc(f)}</span><div class="track"><div class="fill ${v >= 98 ? "good" : "ai"}" style="width:${v}%"></div></div><span class="v">${fmt(v, 1)}%</span></div>`).join("");
  const det = ev.issue_detection;
  const dRow = (label, d) => `<tr><td>${label}</td><td class="num">${d.seeded}</td><td class="num">${d.found}</td><td class="num">${d.false_alarms}</td></tr>`;
  $("#acc-body").innerHTML = `
    <div class="grid g4">
      ${k("Test cases found", `${ev.test_cases_found} / ${ev.test_cases_expected}`, fmt(ev.found_rate, 1) + "%", cls(ev.found_rate))}
      ${k("Field accuracy", fmt(ev.field_accuracy, 1) + "%", "all fields of all test cases", cls(ev.field_accuracy))}
      ${k("Step accuracy", fmt(ev.step_accuracy, 1) + "%", "steps copied exactly", cls(ev.step_accuracy))}
      ${k("Perfect test cases", fmt(ev.perfect_rate, 1) + "%", "every field correct", cls(ev.perfect_rate))}
    </div>
    <div class="grid g2 mt">
      <div class="card"><h2>Accuracy per field</h2><div class="bars">${fieldBars}</div>
        <p class="small muted mt" style="margin-bottom:0">${ev.priority_suggestion.cases} test cases had no priority in the document. The AI suggested one based on the test content and marked it "Priority suggested by AI" for a human to confirm. These are not counted in the priority accuracy.</p></div>
      <div class="card"><h2>Quality problems hidden in the sample set</h2>
        <table class="t"><tr><th>Problem</th><th class="num">Hidden</th><th class="num">Found</th><th class="num">False alarms</th></tr>
        ${dRow("Missing expected result", det.missing_expected)}${dRow("Vague step", det.vague_step)}${dRow("Duplicate test case (both copies)", det.duplicate)}</table>
        <h3 class="mt">Per document layout</h3>
        <table class="t"><tr><th>Layout</th><th class="num">Test cases</th><th class="num">Found</th><th class="num">Perfect</th></tr>
        ${Object.keys(ev.per_layout).sort().map((l) => { const p = ev.per_layout[l]; return `<tr><td><span class="lay ${l}">${l}</span> ${LAYOUT[l]}</td><td class="num">${p.total}</td><td class="num">${p.found}</td><td class="num">${p.perfect}</td></tr>`; }).join("")}</table></div>
    </div>
    <div class="card mt"><h2>Differences found (${ev.errors.length}${ev.errors.length >= 300 ? "+" : ""})</h2>
      ${ev.errors.length ? `<div class="table-wrap" style="max-height:360px"><table class="t"><tr><th>Key</th><th>Field</th><th>Detail</th><th>Document</th></tr>
      ${ev.errors.map((e) => `<tr><td>${esc(e.key)}</td><td>${esc(e.field)}</td><td class="small">${esc(e.detail)}</td><td class="small muted">${esc(e.document)}</td></tr>`).join("")}</table></div>` : `<div class="banner good">No differences - every field matches the answer key.</div>`}
    </div>`;
}

/* ------------------------------------------------------------------ startup screen (launcher) */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function bootStep(id, state, sub) {
  const li = $("#bs-" + id);
  li.className = state;
  if (sub !== undefined) { const s = $("span", li); s.textContent = sub; }
}
async function bootSequence() {
  $("#boot").hidden = false;
  // 1. engine
  bootStep("engine", "run");
  let st = null;
  for (let i = 0; i < 60; i++) {
    try { st = await api("/api/status"); if (st.ai.running) break; } catch (e) {}
    await sleep(1000);
  }
  if (!st || !st.ai.running) { bootStep("engine", "bad", "Ollama did not start. Close this window and try again."); return; }
  bootStep("engine", "ok", "Ollama is running locally");
  // 2. model
  bootStep("model", "run", st.ai.model);
  if (!st.ai.model_ready) {
    bootStep("model", "bad", `${st.ai.model} is not downloaded yet (about 5 GB, one time, needs internet)`);
    $("#boot-extra").innerHTML = `<div class="progress" id="pull-prog" style="display:none"><div id="pull-bar"></div></div><div class="small muted mt" id="pull-msg"></div>
      <div class="row mt"><button class="btn primary" id="btn-pull">Download AI model</button></div>`;
    await new Promise((resolve) => {
      $("#btn-pull").onclick = async () => {
        $("#btn-pull").disabled = true;
        $("#pull-prog").style.display = "";
        bootStep("model", "run", "Downloading...");
        await api("/api/pull", { method: "POST" });
        for (;;) {
          await sleep(1000);
          const p = await api("/api/pull");
          $("#pull-bar").style.width = p.pull_percent + "%";
          $("#pull-msg").textContent = `${p.pull_message} ${p.pull_percent ? fmt(p.pull_percent, 1) + "%" : ""}`;
          if (p.pull === "done") { $("#boot-extra").innerHTML = ""; return resolve(); }
          if (p.pull === "error") { bootStep("model", "bad", "Download failed: " + p.pull_message); $("#btn-pull").disabled = false; return; }
        }
      };
    });
  }
  bootStep("model", "ok", `${st.ai.model} - downloaded`);
  // 3. GPU warm-up
  bootStep("gpu", "run");
  await api("/api/warmup", { method: "POST" });
  for (let i = 0; i < 180; i++) {
    const w = await api("/api/warmup");
    if (w.warmup === "ready") { bootStep("gpu", "ok", `Loaded in ${w.warmup_seconds} s`); break; }
    if (w.warmup === "error") { bootStep("gpu", "bad", "Could not load the model. You can still try a conversion."); break; }
    await sleep(700);
  }
  bootStep("ready", "ok");
  await loadStatus();
  await sleep(700);
  $("#boot").style.transition = "opacity .4s"; $("#boot").style.opacity = 0;
  await sleep(400);
  $("#boot").hidden = true; $("#boot").style.opacity = 1;
}

/* ------------------------------------------------------------------ "window is open" signals for the launcher */
let beatFails = 0;
const beat = () => fetch("/api/heartbeat", { method: "POST", keepalive: true })
  .then(() => { beatFails = 0; })
  .catch(() => {
    if (++beatFails === 3 && $("#bye").hidden) {      // server gone: say so clearly instead of showing errors
      $("#bye").hidden = false;
      $("#bye-title").textContent = "The app has stopped";
      $("#bye-sub").textContent = "The app and the AI engine are closed. You can close this window.";
      window.close();
    }
  });
beat();
setInterval(beat, 2000);
window.addEventListener("pagehide", () => { try { navigator.sendBeacon("/api/bye"); } catch (e) {} });

/* ------------------------------------------------------------------ exit */
const jobRunning = () => S.job && ["running", "queued"].includes(S.jobState);
window.addEventListener("beforeunload", (e) => {
  if (jobRunning()) { e.preventDefault(); e.returnValue = "A conversion is still running."; }
});
$("#btn-exit").addEventListener("click", async () => {
  let running = 0;
  try { running = (await api("/api/active")).running; } catch (e) {}
  const msg = running
    ? "A conversion is still running. Stop it and exit?\n\nThe AI engine (Ollama) will be closed and the GPU freed."
    : "Exit the app?\n\nThe AI engine (Ollama) will be closed and the GPU freed.";
  if (!confirm(msg)) return;
  S.job = null;
  $("#bye").hidden = false;
  try { await api("/api/shutdown", { method: "POST" }); } catch (e) {}
  await sleep(2500);
  $("#bye-title").textContent = "Stopped";
  $("#bye-sub").textContent = "The app and the AI engine are closed. The GPU is free. You can close this window.";
  window.close();
});

/* ------------------------------------------------------------------ start */
(async function init() {
  if (new URLSearchParams(location.search).get("launch") === "1") {
    history.replaceState(null, "", location.pathname + location.hash);
    await bootSequence();
  }
  try {
    const a = await api("/api/auth/me");
    if (a.user) setMe(a.user); else await showAuth();
  } catch (e) { document.body.insertAdjacentHTML("afterbegin", `<div class="banner bad">Cannot reach the app server: ${esc(e.message)}</div>`); return; }
  try { await loadStatus(); } catch (e) { document.body.insertAdjacentHTML("afterbegin", `<div class="banner bad">Cannot reach the app server: ${esc(e.message)}</div>`); return; }
  const page = location.hash.replace("#", "");
  if (page && $("#page-" + page)) go(page);
  setInterval(async () => { try { const st = await api("/api/status"); S.status.ai = st.ai; const ok = st.ai.running && st.ai.model_ready;
    $("#side-ai").innerHTML = `<span class="dot ${ok ? "ok" : "bad"}"></span>${ok ? "AI ready: " + esc(st.ai.model) : esc(st.ai.running ? "Model not downloaded" : "Ollama not running")}`; renderRunWarn(); } catch (e) {} }, 15000);
})();
