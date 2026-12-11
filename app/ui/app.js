"use strict";
/* Notice Studio UI. No libraries. Talks only to this PC's local server (same origin). */
const $ = s => document.querySelector(s), $$ = s => Array.from(document.querySelectorAll(s));
const HDR = { "X-NoticeStudio": "1", "Content-Type": "application/json" };
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function api(path, body, opt) {
  const o = body === undefined ? {} : { method: "POST", headers: HDR, body: JSON.stringify(body) };
  if (opt) Object.assign(o, opt);
  const r = await fetch(path, o);
  let j = {}; try { j = await r.json(); } catch (e) {}
  if (!r.ok) { const e = new Error(j.error || ("Something went wrong (" + r.status + ")")); e.code = j.code; e.status = r.status; throw e; }
  return j;
}
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const FIELDS = ["headline", "dates", "times", "location", "contact_name", "contact_email", "contact_phone", "links", "action", "details"];
const TYPES = [
  ["closure", "Closure", '<rect x="4" y="11" width="16" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'],
  ["deadline", "Deadline", '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'],
  ["outage", "IT / outage", '<rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><path d="M7 7h.01M7 17h.01"/>'],
  ["event", "Event", '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>'],
  ["policy", "Policy", '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>'],
  ["emergency", "Emergency", '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>']];
const LN = { en: "English", es: "Spanish" };

const S = {
  settings: {}, ollama: { running: false, models: [] }, templates: [], drafts: [], id: "", name: "", form: {}, en: {}, es: {}, subjects: { en: [], es: [] },
  synced: { en: "", es: "", en_subject: "", es_subject: "" }, model: "", dirty: false, report: null, job: null, undo: null, modal: null, lastDraft: null, dataDir: ""
};

/* ---------------------------------------------------------------- toasts, confirm */
function toast(msg, kind, label, fn, ms) {
  const t = document.createElement("div"); t.className = "toast " + (kind || ""); t.setAttribute("role", "status");
  t.innerHTML = "<span>" + esc(msg) + "</span>";
  if (label) { const b = document.createElement("button"); b.className = "btn sm"; b.textContent = label; b.onclick = () => { fn(); t.remove(); }; t.appendChild(b); }
  const tb = $("#toasts"); tb.appendChild(t); while (tb.children.length > 3) tb.firstChild.remove(); setTimeout(() => t.remove(), ms || (kind === "err" ? 9000 : 4500));
}
function askConfirm(msg, okLabel) {
  return new Promise(res => {
    const ov = document.createElement("div"); ov.className = "ov show"; ov.dataset.dyn = "1"; ov.innerHTML = '<div class="modal" style="width:min(460px,90vw)"><h2>Are you sure?</h2><p style="margin:0">' + esc(msg) +
      '</p><div class="mrow"><button class="btn" data-no>Cancel <kbd>Esc</kbd></button><button class="btn primary" data-yes>' + esc(okLabel || "Yes") + ' <kbd>Enter</kbd></button></div></div>';
    document.body.appendChild(ov);
    const done = v => { document.removeEventListener("keydown", key, true); ov.remove(); res(v); };
    const t0 = Date.now(), key = e => { if (e.ctrlKey || e.metaKey || e.altKey || Date.now() - t0 < 120) { if (e.key === "Enter") e.preventDefault(); return; } if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); } else if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); done(true); } };
    document.addEventListener("keydown", key, true);
    ov.querySelector("[data-no]").onclick = () => done(false); ov.querySelector("[data-yes]").onclick = () => done(true); const box = ov.querySelector(".modal"); box.tabIndex = -1; box.style.outline = "0"; box.focus();
  });
}

/* ---------------------------------------------------------------- state <-> DOM */
function emptyForm() {
  const f = { audience: "all", type: "closure", tone: "neutral" }; FIELDS.forEach(k => f[k] = "");
  const s = S.settings || {}; f.contact_name = s.contact_name || ""; f.contact_email = s.contact_email || ""; f.contact_phone = s.contact_phone || "";
  return f;
}
const blankSide = () => ({ subject: "", body: "", sms: "", social: "" });
function readDOM() {
  const form = { audience: ($("input[name=aud]:checked") || {}).value || "all", type: ($("input[name=ntype]:checked") || {}).value || "closure", tone: $("#tone").value };
  FIELDS.forEach(k => form[k] = $("#f_" + k).value);
  S.form = form; S.name = $("#draftName").value;
  ["en", "es"].forEach(l => ["subject", "body", "sms", "social"].forEach(k => S[l][k] = $("#" + l + "_" + k).value));
}
function writeDOM() {
  const f = S.form;
  $$("input[name=aud]").forEach(r => r.checked = r.value === f.audience);
  $$("input[name=ntype]").forEach(r => r.checked = r.value === f.type);
  $("#tone").value = f.tone || "neutral";
  FIELDS.forEach(k => $("#f_" + k).value = f[k] || "");
  $("#draftName").value = S.name || "";
  ["en", "es"].forEach(l => ["subject", "body", "sms", "social"].forEach(k => $("#" + l + "_" + k).value = S[l][k] || ""));
  renderOpts("en"); renderOpts("es"); renderMeta(); renderStale(); renderTitle();
}
function collect() { readDOM(); return { id: S.id, name: S.name, form: S.form, en: S.en, es: S.es, subjects: S.subjects, synced: S.synced, model: S.model }; }
function load(d) {
  d = d || {};
  S.id = d.id || ""; S.name = d.name || ""; S.form = Object.assign(emptyForm(), d.form || {}); S.en = Object.assign(blankSide(), d.en || {}); S.es = Object.assign(blankSide(), d.es || {});
  S.subjects = Object.assign({ en: [], es: [] }, d.subjects || {}); S.synced = Object.assign({ en: "", es: "", en_subject: "", es_subject: "" }, d.synced || {}); S.model = d.model || "";
  S.dirty = false; S.report = null; writeDOM(); renderDirty(); scheduleCheck(0);
}
function hasContent() { readDOM(); return !!(S.en.body.trim() || S.es.body.trim() || FIELDS.some(k => !["contact_name", "contact_email", "contact_phone"].includes(k) && S.form[k].trim())); }
function snapshot() { return JSON.parse(JSON.stringify(collect())); }

/* ---------------------------------------------------------------- rendering */
function renderTitle() { document.title = (S.name || S.form.headline || "Untitled notice").slice(0, 60) + " – Notice Studio"; }
function renderDirty() { $("#dirty").style.display = S.dirty ? "" : "none"; }
function renderOpts(l) {
  const box = $("#opts_" + l); box.innerHTML = "";
  (S.subjects[l] || []).forEach(s => { const b = document.createElement("button"); b.type = "button"; b.textContent = s; b.title = s; if (s === S[l].subject) b.className = "cur";
    b.onclick = () => { $("#" + l + "_subject").value = s; markDirty(); renderOpts(l); }; box.appendChild(b); });
}
function wordCount(t) { const m = (t || "").match(/[A-Za-zÁÉÍÓÚÜáéíóúüñÑ0-9'’-]+/g); return m ? m.length : 0; }
function renderMeta() {
  readDOM();
  ["en", "es"].forEach(l => {
    const r = S.report && S.report.reading && S.report.reading[l]; let h = "<span>" + wordCount(S[l].body) + " words</span>";
    if (r && r.words) {
      const txt = l === "en" ? "Grade " + r.grade + " · " + r.label : "INFLESZ " + r.score + " · " + r.label;
      h += '<span class="rl ' + (r.ok ? "ok" : "bad") + '" title="' + esc(r.metric) + '">' + esc(txt) + "</span>";
    }
    $("#meta_" + l).innerHTML = h;
    ["sms", "social"].forEach(k => {
      const t = S[l][k] || "", el = $("#" + l + "_" + (k === "sms" ? "smsc" : "socc"));
      let lim = k === "sms" ? 160 : 280, extra = "";
      const si = S.report && S.report.sms && S.report.sms[l];
      if (k === "sms" && si && t) { lim = si.limit; extra = " · " + si.encoding; }
      el.textContent = t ? t.length + "/" + lim + extra : ""; el.className = t.length > lim ? "over" : "";
    });
  });
}
function renderStale() {
  readDOM();
  const enEdited = S.synced.en && S.en.body !== S.synced.en && S.es.body.trim(), esEdited = S.synced.es && S.es.body !== S.synced.es && S.en.body.trim();
  $("#staleEn").classList.toggle("show", !!enEdited); $("#staleEs").classList.toggle("show", !!esEdited);
}
function renderOllama() {
  const o = S.ollama; $("#aiDot").className = "dot " + (o.running ? "on" : "off");
  $("#aiText").textContent = o.running ? ("Ollama · " + (o.selected || "no model")) : "Ollama is off";
  const b = $("#banner"), btn = $("#bannerBtn");
  if (!o.running) {
    b.className = "show"; btn.style.display = "";
    if (o.installed) { $("#bannerMsg").textContent = "Ollama isn't running on this PC, so drafting and translating are off until it starts. You can still write, edit, check and export. Nothing leaves this PC."; btn.textContent = "Start Ollama"; btn.onclick = startOllama; }
    else { $("#bannerMsg").textContent = "Ollama isn't installed on this PC, so drafting and translating are off. You can still write, edit, check and export. Install Ollama (ollama.com) or ask IT to."; btn.style.display = "none"; }
  } else if (o.selected_error) {
    b.className = "show warn"; $("#bannerMsg").textContent = o.selected_error; btn.style.display = ""; btn.textContent = "Open settings"; btn.onclick = openSettings;
  } else { b.className = ""; btn.style.display = "none"; }
  $("#modelInfo").textContent = o.running && o.selected ? "Model " + o.selected + (S.lastDraft ? " · last draft " + S.lastDraft + "s" : "") : "";
}
function renderReport() {
  const r = S.report; if (!r) return;
  const sm = r.summary, ring = $("#ring");
  const word = { empty: ["–", "Nothing to check yet", "Draft or write a notice to see the checks."], ok: ["✓", "Both versions agree", "No differences found."],
    review: ["!", sm.warnings + " thing" + (sm.warnings === 1 ? "" : "s") + " to review", "Nothing is inconsistent, but take a look."],
    problems: [String(sm.errors), sm.errors + " difference" + (sm.errors === 1 ? "" : "s") + " to fix", "Facts differ between the languages or are missing."] }[sm.status];
  ring.className = "ring " + sm.status; ring.textContent = word[0]; $("#sumTitle").textContent = word[1]; $("#sumSub").textContent = word[2];
  const il = $("#issues");
  il.innerHTML = r.issues.length ? "" : '<div class="empty">' + (sm.status === "empty" ? "No notice yet." : "Dates, times, links, numbers and contact details match.") + "</div>";
  r.issues.forEach(i => {
    const d = document.createElement("div"); d.className = "iss " + i.level; d.tabIndex = 0; d.title = "Click to go to the text";
    d.innerHTML = '<span class="tag ' + (i.lang === "both" ? "" : i.lang) + '">' + (i.lang === "both" ? "EN·ES" : i.lang.toUpperCase()) + "</span><span>" + esc(i.message) + "</span>";
    const go = () => { const t = $("#" + (i.lang === "es" ? "es" : "en") + "_body"); t.focus(); }; d.onclick = go; d.onkeydown = e => { if (e.key === "Enter") go(); }; il.appendChild(d);
  });
  const rd = $("#reading"); rd.innerHTML = "";
  ["en", "es"].forEach(l => {
    const x = r.reading[l]; if (!x || !x.words) return;
    const g = document.createElement("div"); g.className = "gauge";
    let pct, mark, left;
    if (l === "en") { pct = Math.max(4, Math.min(100, 100 - (x.grade / 16) * 100)); mark = 100 - (x.target / 16) * 100; left = "Grade " + x.grade + " · " + x.label; }
    else { pct = Math.max(4, Math.min(100, x.score)); mark = x.target; left = "INFLESZ " + x.score + " · " + x.label; }
    g.innerHTML = '<div class="gl"><span><b style="color:var(--' + l + ')">' + l.toUpperCase() + "</b> " + esc(left) + '</span><span style="color:var(--muted)">' + x.avg_sentence + " words/sentence</span></div>" +
      '<div class="bar"><i style="width:' + pct + '%"></i><s style="left:' + mark + '%" title="target"></s></div>';
    rd.appendChild(g);
  });
  if (!rd.children.length) rd.innerHTML = '<div class="empty">Appears once there is text.</div>';
  const ms = $("#missing"); ms.innerHTML = r.missing.length ? "" : '<div class="empty">Nothing important is missing from the brief.</div>';
  r.missing.forEach(m => {
    const d = document.createElement("div"); d.className = "miss " + m.level; d.tabIndex = 0;
    d.innerHTML = "<i></i><span><b>" + esc(m.label) + "</b> " + (m.level === "required" ? "(needed)" : "(suggested)") + "<small>" + esc(m.why) + "</small></span>";
    const go = () => { const id = m.field === "contact" ? "contact_name" : m.field; showBrief(); $("#f_" + id).focus(); }; d.onclick = go; d.onkeydown = e => { if (e.key === "Enter") go(); }; ms.appendChild(d);
  });
  $$(".f .need").forEach(n => { n.textContent = ""; n.className = "need"; });
  r.missing.forEach(m => { const id = m.field === "contact" ? "contact_name" : m.field, n = document.querySelector('.f[data-f="' + id + '"] .need'); if (n) { n.textContent = m.level === "required" ? "needed" : "suggested"; n.className = "need " + (m.level === "required" ? "req" : "rec"); } });
  renderMeta();
}

/* ---------------------------------------------------------------- change tracking */
let tCheck = 0, tSave = 0;
function markDirty() { S.dirty = true; renderDirty(); renderStale(); renderMeta(); renderTitle(); scheduleCheck(650); clearTimeout(tSave); tSave = setTimeout(autosave, 1000); }
function scheduleCheck(ms) { clearTimeout(tCheck); tCheck = setTimeout(runCheck, ms); }
async function runCheck() {
  readDOM();
  try { S.report = await api("/api/check", { form: S.form, en: S.en, es: S.es }); renderReport(); } catch (e) { /* server restarting: ignore */ }
}
async function autosave() {
  try { await api("/api/current", { draft: collect() }); $("#saved").textContent = "Autosaved " + new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); } catch (e) {}
}

/* ---------------------------------------------------------------- AI jobs */
function showProg(on, txt) { $$(".body,.subj input,.short textarea").forEach(t => t.readOnly = on); $("#prog").classList.toggle("on", on); document.body.classList.toggle("busy", on); if (txt) $("#progText").textContent = txt; $$("#bDraft,#bToEs,#bToEn,#bExtras").forEach(b => b.disabled = on); }
function aiError(e) {
  const msg = e.message || "Something went wrong.";
  toast(msg, "err"); if (e.code === "not_running" || e.code === "not_installed") refreshOllama();
}
function applyPartial(p) {
  Object.keys(p).forEach(l => { const x = p[l]; S[l].subject = x.subject || S[l].subject; S[l].body = x.body || ""; if (x.sms) S[l].sms = x.sms; if (x.social) S[l].social = x.social; if (x.subjects && x.subjects.length) S.subjects[l] = x.subjects; });
  writeDOM(); renderMeta();
}
async function runAI(path, payload, label, onPartial) {
  if (S.job) { toast("The AI is already working. Press Esc to stop it."); return null; }
  let started;
  try { started = await api(path, payload); } catch (e) { aiError(e); return null; }
  S.job = started.job.id; showProg(true, label + "…"); let seen = 0;
  try {
    for (;;) {
      await sleep(450);
      const j = await api("/api/job/" + S.job);
      $("#progText").textContent = (j.stage || label) + "… " + Math.round(j.seconds) + "s" + (j.tokens ? " · " + j.tokens + " tokens" : "");
      if (onPartial && j.partial && j.partial_version > seen) { seen = j.partial_version; onPartial(j.partial); }
      if (j.state === "done") return j.result;
      if (j.state === "cancelled") { toast("Stopped."); return null; }
      if (j.state === "error") { aiError({ message: j.error.message, code: j.error.code }); return null; }
    }
  } catch (e) { toast("Lost contact with the app's local server. Reopen Notice Studio.", "err"); return null; }
  finally { S.job = null; showProg(false); }
}
async function stopAI() { if (S.job) { try { await api("/api/job/" + S.job + "/cancel", {}); } catch (e) {} } }

async function doDraft() {
  readDOM();
  if (!(S.form.headline.trim() || S.form.details.trim())) { toast("Add what is happening (or some details) first.", "err"); showBrief(); $("#f_headline").focus(); return; }
  if ((S.en.body.trim() || S.es.body.trim()) && !(await askConfirm("Drafting again replaces the English and Spanish text on screen. You can undo it with Alt+Z.", "Draft again"))) return;
  const before = snapshot();
  const r = await runAI("/api/ai/draft", { form: S.form }, "Drafting", applyPartial);
  if (!r) { if (S.en.body !== before.en.body || S.es.body !== before.es.body) { S.undo = before; toast("Stopped early. What was finished is on screen.", "", "Undo", undoAI, 9000); markDirty(); } return; }
  S.undo = before; S.model = r.model; S.lastDraft = r.seconds;
  ["en", "es"].forEach(l => { S[l].subject = r[l].subject; S[l].body = r[l].body; S[l].sms = r[l].sms; S[l].social = r[l].social; S.subjects[l] = r.subjects[l] || []; });
  S.synced = { en: S.en.body, es: S.es.body, en_subject: S.en.subject, es_subject: S.es.subject };
  writeDOM(); markDirty(); renderOllama();
  toast("Drafted in " + r.seconds + "s with " + r.model + (r.repaired ? " (Spanish was corrected once)" : "") + ".", "ok", "Undo", undoAI, 9000);
}
async function doTranslate(src, dst) {
  readDOM();
  const sb = S[src].body.trim();
  if (!sb && !S[src].subject.trim()) { toast("Write something in " + LN[src] + " first.", "err"); $("#" + src + "_body").focus(); return; }
  const fields = { body: S[src].body };
  if (S[src].subject.trim() && (S[src].subject !== S.synced[src + "_subject"] || !S[dst].subject.trim())) fields.subject = S[src].subject;
  const before = snapshot();
  const r = await runAI("/api/ai/translate", { src, dst, fields, previous: S.synced[src], target: S[dst].body, form: S.form }, "Translating your edit"); if (!r) return;
  S.undo = before; S.model = r.model;
  if (r.fields.body) S[dst].body = r.fields.body; if (r.fields.subject) S[dst].subject = r.fields.subject;
  S.synced[src] = S[src].body; S.synced[dst] = S[dst].body; S.synced[src + "_subject"] = S[src].subject; S.synced[dst + "_subject"] = S[dst].subject;
  writeDOM(); markDirty();
  toast((r.mode === "paragraphs" ? "Updated only the changed paragraphs in " : "Translated into ") + LN[dst] + " in " + r.seconds + "s.", "ok", "Undo", undoAI, 8000);
}
async function doExtras() {
  readDOM();
  if (!S.en.body.trim() && !S.es.body.trim()) { toast("Draft or write the notice first.", "err"); return; }
  const before = snapshot();
  const r = await runAI("/api/ai/extras", { form: S.form, bodies: { en: S.en.body, es: S.es.body } }, "Writing subject lines"); if (!r) return;
  S.undo = before;
  ["en", "es"].forEach(l => { if (r[l]) { S.subjects[l] = r[l].subjects; if (r[l].subjects[0]) S[l].subject = r[l].subjects[0]; S[l].sms = r[l].sms; S[l].social = r[l].social; } });
  writeDOM(); markDirty(); toast("Refreshed subject lines and short versions.", "ok", "Undo", undoAI);
}
function undoAI() { if (!S.undo) { toast("Nothing to undo."); return; } const u = S.undo; S.undo = null; const id = S.id; load(u); S.id = id; markDirty(); toast("Undone.", "ok"); }
async function refreshOllama() { try { S.ollama = (await api("/api/status")).ollama; } catch (e) { return; } renderOllama(); }
async function startOllama() {
  $("#bannerBtn").disabled = true; $("#bannerBtn").textContent = "Starting…";
  try { S.ollama = (await api("/api/ollama/start", {})).ollama; toast("Ollama is running.", "ok"); } catch (e) { toast(e.message, "err"); }
  $("#bannerBtn").disabled = false; renderOllama();
}

/* ---------------------------------------------------------------- drafts, templates, settings, export */
async function saveDraft() {
  const d = collect(); if (!d.name.trim() && !d.form.headline.trim() && !d.en.body.trim()) { toast("Nothing to save yet.", "err"); return; }
  try { const r = await api("/api/drafts/save", { id: S.id, draft: d }); S.id = r.draft.id; S.name = r.draft.name; S.drafts = r.drafts; $("#draftName").value = S.name; S.dirty = false; renderDirty(); renderTitle(); toast("Saved “" + S.name + "”.", "ok"); autosave(); }
  catch (e) { toast(e.message, "err"); }
}
async function newNotice() {
  if (hasContent() && S.dirty && !(await askConfirm("Start a new notice? Unsaved changes to this one will be lost (your last autosave is kept until the next one).", "Start new"))) return;
  load({}); $("#f_headline").focus();
}
function openModal(id, focusSel) {
  closeAllModals(); S.modal = { id, prev: document.activeElement, list: null }; $("#" + id).classList.add("show");
  const f = focusSel ? $(focusSel) : $("#" + id).querySelector("input,textarea,select,button"); if (f) setTimeout(() => f.focus(), 30);
}
function closeAllModals() { $$(".ov.show").forEach(o => { if (!o.dataset.dyn) o.classList.remove("show"); }); const p = S.modal && S.modal.prev; S.modal = null; if (p && p.focus) try { p.focus(); } catch (e) {} }
function setList(items, idx) { S.modal.list = { items, idx: idx || 0 }; }
function moveList(d) {
  const L = S.modal && S.modal.list; if (!L || !L.items.length) return; L.idx = (L.idx + d + L.items.length) % L.items.length;
  $$("#" + S.modal.id + " .item").forEach((el, i) => el.classList.toggle("sel", i === L.idx)); const el = $$("#" + S.modal.id + " .item")[L.idx]; if (el) el.scrollIntoView({ block: "nearest" });
}
function fmtWhen(t) { if (!t) return ""; const d = new Date(t); return isNaN(d) ? "" : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); }
function openDrafts() {
  openModal("ovOpen", "#openQ"); $("#openQ").value = ""; renderDrafts();
}
function renderDrafts() {
  const q = $("#openQ").value.toLowerCase().trim(), box = $("#openList");
  const items = S.drafts.filter(d => !q || (d.name + " " + d.type + " " + d.audience).toLowerCase().includes(q));
  box.innerHTML = items.length ? "" : '<div class="empty">' + (S.drafts.length ? "No drafts match." : "No saved drafts yet. Press Ctrl+S to save one.") + "</div>";
  items.forEach((d, i) => {
    const el = document.createElement("div"); el.className = "item" + (i === 0 ? " sel" : ""); el.tabIndex = 0;
    el.innerHTML = '<div class="grow"><b>' + esc(d.name) + "</b><small>" + esc((d.type || "") + " · " + (d.audience || "") + " · " + fmtWhen(d.updated)) + "</small></div><span class=\"rl\">" + (d.has_en ? "EN" : "–") + " " + (d.has_es ? "ES" : "–") + "</span>";
    el.onclick = () => openDraft(d.id); box.appendChild(el);
  });
  setList(items, 0); S.modal.list.onEnter = it => openDraft(it.id); S.modal.list.onDelete = it => deleteDraft(it);
}
async function openDraft(id) {
  if (hasContent() && S.dirty && !(await askConfirm("Open another draft? Unsaved changes to this one will be lost.", "Open"))) return;
  try { const d = await api("/api/drafts/" + id); closeAllModals(); load(d); toast("Opened “" + d.name + "”.", "ok"); } catch (e) { toast(e.message, "err"); }
}
async function deleteDraft(it) {
  if (!(await askConfirm("Delete “" + it.name + "”? It moves to the _trash folder inside your drafts folder.", "Delete"))) return;
  const r = await api("/api/drafts/delete", { id: it.id }); S.drafts = r.drafts; if (S.id === it.id) S.id = ""; renderDrafts(); toast("Deleted.", "ok");
}
function openTemplates() { openModal("ovTpl"); renderTemplates(); }
function renderTemplates() {
  const box = $("#tplList"); box.innerHTML = "";
  S.templates.forEach((t, i) => {
    const el = document.createElement("div"); el.className = "item" + (i === 0 ? " sel" : ""); el.tabIndex = 0;
    el.innerHTML = '<div class="grow"><b>' + esc(t.name) + "</b><small>" + esc((t.form.type || "") + " · " + (t.form.audience || "") + (t.builtin ? " · built in" : " · yours")) + "</small></div>";
    el.onclick = () => useTemplate(t); box.appendChild(el);
  });
  setList(S.templates, 0); S.modal.list.onEnter = useTemplate; S.modal.list.onDelete = async t => {
    if (t.builtin) { toast("Built-in templates can't be deleted."); return; }
    if (!(await askConfirm("Delete the template “" + t.name + "”?", "Delete"))) return;
    const r = await api("/api/templates/delete", { id: t.id }); S.templates = r.templates; renderTemplates();
  };
}
async function useTemplate(t) {
  readDOM();
  if (FIELDS.some(k => !k.startsWith("contact_") && S.form[k].trim()) && !(await askConfirm("Replace the brief on screen with “" + t.name + "”?", "Use template"))) return;
  const keep = { contact_name: S.form.contact_name, contact_email: S.form.contact_email, contact_phone: S.form.contact_phone };
  const form = Object.assign(emptyForm(), t.form); Object.keys(keep).forEach(k => { if (!form[k] && keep[k]) form[k] = keep[k]; });
  load({ form, en: t.en, es: t.es, name: "" }); closeAllModals(); markDirty(); toast("Template “" + t.name + "” applied. Fill in the facts, then press Ctrl+Enter.", "ok"); $("#f_headline").focus();
}
function openTplName() { openModal("ovTplName", "#tplName"); $("#tplName").value = ""; }
async function saveTemplate() {
  const name = $("#tplName").value.trim(); if (!name) { $("#tplName").focus(); return; }
  const d = collect(); const r = await api("/api/templates/save", { name, form: d.form, include_text: $("#tplText").checked, draft: d });
  S.templates = r.templates; closeAllModals(); toast("Saved template “" + name + "”.", "ok");
}
function applyTheme() {
  const t = S.settings.theme || "auto", dark = t === "dark" || (t === "auto" && !matchMedia("(prefers-color-scheme: light)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
}
function openSettings() {
  openModal("ovSet", "#s_org_name"); const s = S.settings;
  ["org_name", "contact_name", "contact_phone", "contact_email", "signature_en", "signature_es", "spanish_register", "ollama_url", "theme"].forEach(k => $("#s_" + k).value = s[k] || "");
  const sel = $("#s_model"); sel.innerHTML = '<option value="auto">Automatic (best installed)</option>' + (S.ollama.models || []).map(m => '<option value="' + esc(m.name) + '">' + esc(m.name) + (m.params ? " · " + esc(m.params) : "") + "</option>").join("");
  sel.value = s.model || "auto"; if (sel.value !== (s.model || "auto")) sel.value = "auto";
  renderGloss(s.glossary || []); $("#dataInfo").textContent = "Your drafts, templates and exports are stored in " + S.dataDir;
}
function renderGloss(list) {
  const g = $("#gloss"); g.innerHTML = "";
  list.forEach(x => addGlossRow(x.en, x.es));
}
function addGlossRow(en, es) {
  const r = document.createElement("div"); r.className = "gloss"; r.innerHTML = '<input class="field" placeholder="English term" value="' + esc(en || "") + '"><input class="field" placeholder="Término en español" value="' + esc(es || "") + '"><button class="btn sm ghost" type="button" title="Remove">✕</button>';
  r.querySelector("button").onclick = () => r.remove(); $("#gloss").appendChild(r);
}
async function saveSettings() {
  const s = {}; ["org_name", "contact_name", "contact_phone", "contact_email", "signature_en", "signature_es", "spanish_register", "ollama_url", "theme", "model"].forEach(k => s[k] = $("#s_" + k).value);
  s.glossary = $$("#gloss .gloss").map(r => { const i = r.querySelectorAll("input"); return { en: i[0].value, es: i[1].value }; });
  try { S.settings = (await api("/api/settings", { settings: s })).settings; applyTheme(); closeAllModals(); await refreshOllama(); toast("Settings saved.", "ok"); } catch (e) { toast(e.message, "err"); }
}
function openExport() { readDOM(); if (!S.en.body.trim() && !S.es.body.trim()) { toast("Draft or write the notice first.", "err"); return; } openModal("ovExp", "#expGo"); $("#expOut").textContent = ""; $("#expReveal").style.display = "none"; }
let lastExport = "";
async function doExport() {
  const fmt = $("input[name=efmt]:checked").value, scope = $("input[name=escope]:checked").value;
  try { const r = await api("/api/export", { draft: collect(), fmt, scope, extras: $("#expExtras").checked }); lastExport = r.path; $("#expOut").innerHTML = "Saved: <b>" + esc(r.path) + "</b>"; $("#expReveal").style.display = ""; toast("Exported " + r.name, "ok"); }
  catch (e) { toast(e.message, "err"); }
}
async function copyText(t, label) {
  if (!t.trim()) { toast("There's nothing to copy yet.", "err"); return; }
  try { await navigator.clipboard.writeText(t); } catch (e) { const a = document.createElement("textarea"); a.value = t; document.body.appendChild(a); a.select(); document.execCommand("copy"); a.remove(); }
  toast("Copied " + label + ".", "ok");
}
const sideText = l => { readDOM(); const d = S[l]; return (d.subject ? (l === "en" ? "Subject: " : "Asunto: ") + d.subject + "\n\n" : "") + d.body; };
async function copyFormatted() {
  readDOM(); try {
    const r = await api("/api/render", { draft: collect(), scope: "both", extras: false });
    if (window.ClipboardItem) await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([r.html], { type: "text/html" }), "text/plain": new Blob([r.text], { type: "text/plain" }) })]); else await navigator.clipboard.writeText(r.text);
    toast("Copied both languages, formatted for pasting into an email.", "ok");
  } catch (e) { toast(e.message || "Couldn't copy.", "err"); }
}
function cycleSubject(l) { const list = S.subjects[l] || []; if (!list.length) { toast("No " + LN[l] + " subject suggestions yet."); return; } readDOM(); let i = list.indexOf(S[l].subject); i = (i + 1) % list.length; $("#" + l + "_subject").value = list[i]; markDirty(); renderOpts(l); }
function showBrief() { const L = $("#layout"); L.classList.remove("nobrief", "showchecks"); }
function toggleBrief() { $("#layout").classList.toggle("nobrief"); }
function toggleChecks() { const L = $("#layout"); if (matchMedia("(max-width:1280px)").matches) L.classList.toggle("showchecks"); else L.classList.toggle("nochecks"); }

/* ---------------------------------------------------------------- commands and shortcuts */
const A = [];
function act(group, title, keys, run, extra) { A.push(Object.assign({ group, title, keys, run }, extra || {})); }
const setAud = v => () => { $$("input[name=aud]").forEach(r => r.checked = r.value === v); markDirty(); showBrief(); };
const setType = v => () => { $$("input[name=ntype]").forEach(r => r.checked = r.value === v); markDirty(); showBrief(); };
act("Write", "Draft both languages", ["Ctrl+Enter"], doDraft);
act("Write", "Translate my English edit into Spanish", ["Ctrl+]"], () => doTranslate("en", "es"));
act("Write", "Translate my Spanish edit into English", ["Ctrl+["], () => doTranslate("es", "en"));
act("Write", "Refresh subject lines, SMS and social posts", ["Alt+R"], doExtras);
act("Write", "Next English subject suggestion", ["Alt+E"], () => cycleSubject("en"));
act("Write", "Next Spanish subject suggestion", ["Alt+S"], () => cycleSubject("es"));
act("Write", "Undo the last AI change", ["Alt+Z"], undoAI);
act("Write", "Stop the AI", ["Esc"], stopAI, { noKey: true });
act("Notice", "Save draft", ["Ctrl+S"], saveDraft);
act("Notice", "Open a saved draft…", ["Ctrl+O"], openDrafts);
act("Notice", "New notice", ["Alt+N"], newNotice);
act("Notice", "Templates…", ["Alt+T"], openTemplates);
act("Notice", "Save the brief as a template…", ["Alt+Shift+T"], openTplName);
act("Notice", "Export (HTML, Markdown or text)…", ["Alt+X"], openExport);
act("Copy", "Copy English (subject and text)", ["Alt+C"], () => copyText(sideText("en"), "the English notice"));
act("Copy", "Copy Spanish (asunto y texto)", ["Alt+Shift+C"], () => copyText(sideText("es"), "the Spanish notice"));
act("Copy", "Copy both languages", ["Alt+A"], () => copyText(sideText("en") + "\n\n" + "-".repeat(40) + "\n\n" + sideText("es"), "both languages"));
act("Copy", "Copy both, formatted for email", ["Alt+H"], copyFormatted);
act("Copy", "Copy English text only", [], () => { readDOM(); copyText(S.en.body, "the English text"); });
act("Copy", "Copy Spanish text only", [], () => { readDOM(); copyText(S.es.body, "the Spanish text"); });
act("Copy", "Copy English SMS", [], () => { readDOM(); copyText(S.en.sms, "the English SMS"); });
act("Copy", "Copy Spanish SMS", [], () => { readDOM(); copyText(S.es.sms, "the Spanish SMS"); });
act("Go to", "Focus the brief", ["Alt+0"], () => { showBrief(); $("#f_headline").focus(); });
act("Go to", "Focus English", ["Alt+1"], () => $("#en_body").focus());
act("Go to", "Focus Spanish", ["Alt+2"], () => $("#es_body").focus());
act("Go to", "Run the checks now", ["Alt+K"], async () => { await runCheck(); toast("Checked: " + S.report.summary.errors + " differences, " + S.report.summary.warnings + " to review.", S.report.summary.errors ? "err" : "ok"); });
act("Go to", "Show or hide the brief panel", ["Ctrl+B"], toggleBrief);
act("Go to", "Show or hide the checks panel", ["Ctrl+\\"], toggleChecks);
act("Go to", "Command palette", ["Ctrl+K"], openPalette);
act("Go to", "Settings…", ["Ctrl+,"], openSettings);
act("Go to", "Keyboard shortcuts", ["?", "F1", "Ctrl+/"], openKeys);
act("Go to", "Start Ollama", ["Alt+O"], () => { if (S.ollama.running) toast("Ollama is already running.", "ok"); else startOllama(); });
act("Go to", "Switch between dark and light", ["Alt+L"], () => { S.settings.theme = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark"; applyTheme(); api("/api/settings", { settings: { theme: S.settings.theme } }).catch(() => {}); });
[["students", "Students"], ["faculty", "Faculty"], ["staff", "Staff"], ["all", "Everyone"]].forEach(([v, n], i) => act("Brief", "Audience: " + n, ["Alt+Shift+" + (i + 1)], setAud(v)));
TYPES.forEach(([v, n]) => act("Brief", "Notice type: " + n, [], setType(v)));

function normCombo(e) {
  let k = e.key; if (k === " ") k = "Space"; if (k.length === 1) k = k.toUpperCase();
  const sym = k.length === 1 && !/[A-Z0-9]/.test(k);
  if (e.altKey && /^Digit\d$/.test(e.code)) k = e.code.slice(5);
  const p = []; if (e.ctrlKey || e.metaKey) p.push("Ctrl"); if (e.altKey) p.push("Alt"); if (e.shiftKey && !sym) p.push("Shift"); p.push(k); return p.join("+");
}
function openKeys() {
  openModal("ovKeys"); const g = {}; A.filter(a => a.keys.length).forEach(a => (g[a.group] = g[a.group] || []).push(a));
  let h = ""; Object.keys(g).forEach(k => { h += "<h4 class=\"sc\" style=\"display:block;border:0\">" + esc(k) + "</h4>" + g[k].map(a => '<div class="sc"><span>' + esc(a.title) + '</span><span class="keys">' + a.keys.map(x => "<kbd>" + esc(x) + "</kbd>").join(" ") + "</span></div>").join(""); });
  h += '<h4 class="sc" style="display:block;border:0">Anywhere in Windows</h4><div class="sc"><span>Open Notice Studio</span><span class="keys"><kbd>Ctrl+Alt+B</kbd></span></div>';
  h += '<h4 class="sc" style="display:block;border:0">In lists and dialogs</h4><div class="sc"><span>Choose an item</span><span class="keys"><kbd>↑</kbd> <kbd>↓</kbd></span></div><div class="sc"><span>Open / use / confirm</span><span class="keys"><kbd>Enter</kbd></span></div><div class="sc"><span>Delete the chosen item</span><span class="keys"><kbd>Delete</kbd></span></div><div class="sc"><span>Close or stop</span><span class="keys"><kbd>Esc</kbd></span></div><div class="sc"><span>Change audience or notice type</span><span class="keys"><kbd>←</kbd> <kbd>→</kbd></span></div>';
  $("#keysGrid").innerHTML = h;
}
let palSel = 0, palItems = [];
function openPalette() { openModal("ovPal", "#palIn"); $("#palIn").value = ""; renderPalette(); }
function renderPalette() {
  const q = $("#palIn").value.toLowerCase().split(/\s+/).filter(Boolean);
  palItems = A.filter(a => !a.noKey || true).filter(a => q.every(w => (a.title + " " + a.group).toLowerCase().includes(w))); palSel = 0;
  const box = $("#palList"); box.innerHTML = "";
  palItems.forEach((a, i) => { const el = document.createElement("div"); el.className = "item" + (i === 0 ? " sel" : ""); el.innerHTML = '<div class="grow"><b>' + esc(a.title) + "</b><small>" + esc(a.group) + '</small></div><span class="keys">' + a.keys.slice(0, 1).map(x => "<kbd>" + esc(x) + "</kbd>").join("") + "</span>"; el.onclick = () => { closeAllModals(); setTimeout(a.run, 20); }; box.appendChild(el); });
  if (!palItems.length) box.innerHTML = '<div class="empty">No matching command.</div>';
}
function palMove(d) { if (!palItems.length) return; palSel = (palSel + d + palItems.length) % palItems.length; $$("#palList .item").forEach((el, i) => el.classList.toggle("sel", i === palSel)); const el = $$("#palList .item")[palSel]; if (el) el.scrollIntoView({ block: "nearest" }); }

document.addEventListener("keydown", e => {
  if (document.querySelector(".ov[data-dyn]")) return;     // a confirm box handles its own keys
  const m = S.modal;
  if (e.key === "Escape") { if (m) { e.preventDefault(); closeAllModals(); } else if (S.job) { e.preventDefault(); stopAI(); } return; }
  if (m && m.id === "ovPal") {
    if (e.key === "ArrowDown") { e.preventDefault(); palMove(1); return; } if (e.key === "ArrowUp") { e.preventDefault(); palMove(-1); return; }
    if (e.key === "Enter") { e.preventDefault(); const a = palItems[palSel]; if (a) { closeAllModals(); setTimeout(a.run, 20); } return; }
    return;
  }
  if (m && m.list) {
    const typing = e.target.id === "openQ";
    if (e.key === "ArrowDown") { e.preventDefault(); moveList(1); return; } if (e.key === "ArrowUp") { e.preventDefault(); moveList(-1); return; }
    if (e.key === "Enter" && m.list.items[m.list.idx]) { e.preventDefault(); m.list.onEnter(m.list.items[m.list.idx]); return; }
    if (e.key === "Delete" && !typing && m.list.items[m.list.idx] && m.list.onDelete) { e.preventDefault(); m.list.onDelete(m.list.items[m.list.idx]); return; }
    return;
  }
  if (m) {
    const prim = { ovExp: "#expGo", ovSet: "#setSave", ovTplName: "#tplSaveGo" }[m.id];
    if (prim && ((e.key === "Enter" && !(e.target.tagName === "TEXTAREA") && (m.id !== "ovSet" || e.ctrlKey)) || (e.key === "Enter" && e.ctrlKey))) { e.preventDefault(); $(prim).click(); return; }
    if (!(e.ctrlKey && /^[sk,]$/i.test(e.key))) return;
  }
  const c = normCombo(e), tag = (e.target.tagName || "").toLowerCase(), typing = tag === "input" || tag === "textarea" || tag === "select";
  const a = A.find(x => x.keys.includes(c));
  if (!a) return;
  if (typing && (c === "?" || c === "F1" && false)) return;
  e.preventDefault(); e.stopPropagation(); a.run();
}, true);
$("#palIn").addEventListener("input", renderPalette);
$("#openQ").addEventListener("input", renderDrafts);
$$("[data-close]").forEach(b => b.onclick = closeAllModals);
$$(".ov").forEach(o => o.addEventListener("mousedown", e => { if (e.target === o) closeAllModals(); }));

/* ---------------------------------------------------------------- wire up */
$("#bNew").onclick = newNotice; $("#bOpen").onclick = openDrafts; $("#bTpl").onclick = openTemplates; $("#bSave").onclick = saveDraft; $("#bExport").onclick = openExport;
$("#bSet").onclick = openSettings; $("#bKeys").onclick = openKeys; $("#bDraft").onclick = doDraft; $("#bToEs").onclick = () => doTranslate("en", "es"); $("#bToEn").onclick = () => doTranslate("es", "en");
$("#bCopyEn").onclick = () => copyText(sideText("en"), "the English notice"); $("#bCopyEs").onclick = () => copyText(sideText("es"), "the Spanish notice");
$("#bExtras").onclick = doExtras; $("#bStop").onclick = stopAI; $("#staleEn").onclick = () => doTranslate("en", "es"); $("#staleEs").onclick = () => doTranslate("es", "en");
$("#aiChip").onclick = () => { if (!S.ollama.running) startOllama(); else openSettings(); };
$("#bTplSave").onclick = openTplName; $("#tplSaveGo").onclick = saveTemplate; $("#expGo").onclick = doExport; $("#expReveal").onclick = () => api("/api/reveal", { path: lastExport }).catch(e => toast(e.message, "err"));
$("#setSave").onclick = saveSettings; $("#glossAdd").onclick = () => addGlossRow("", "");
$("#typeGrid").innerHTML = TYPES.map(([v, n, p]) => '<label><input type="radio" name="ntype" value="' + v + '"><svg viewBox="0 0 24 24" aria-hidden="true">' + p + "</svg>" + n + "</label>").join("");
$("#layout").addEventListener("input", e => { if (e.target.closest(".brief,.editors")) markDirty(); });
$("#layout").addEventListener("change", e => { if (e.target.closest(".brief")) markDirty(); });
$("#draftName").addEventListener("input", markDirty);
addEventListener("pagehide", () => { try { fetch("/api/current", { method: "POST", headers: HDR, body: JSON.stringify({ draft: collect() }), keepalive: true }); } catch (e) {} });
matchMedia("(prefers-color-scheme: light)").addEventListener("change", applyTheme);

(async function boot() {
  try {
    const b = await api("/api/bootstrap");
    S.settings = b.settings; S.ollama = b.ollama; S.templates = b.templates; S.drafts = b.drafts; S.dataDir = b.data_dir; $("#ver").textContent = "v" + b.version;
    applyTheme(); renderOllama();
    const cur = b.current;
    if (cur && ((cur.en && cur.en.body) || (cur.es && cur.es.body) || (cur.form && (cur.form.headline || cur.form.details)))) { load(cur); S.id = cur.id || ""; toast("Restored where you left off.", "ok", "Start fresh", () => load({}), 6000); }
    else load({});
  } catch (e) { $("#banner").className = "show"; $("#bannerMsg").textContent = "Can't reach the Notice Studio server on this PC. Close this window and open Notice Studio again."; return; }
  setInterval(() => api("/api/ping", {}).catch(() => {}), 10000);
  setInterval(() => { if (!S.job) refreshOllama(); }, 8000);
  window.__nsReady = true;
})();
