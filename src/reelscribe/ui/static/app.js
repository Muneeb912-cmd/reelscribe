/* reelscribe web UI. No framework, no external requests. */
"use strict";

const TOKEN = document.querySelector('meta[name="reelscribe-token"]').content;
const $ = (sel) => document.querySelector(sel);
const TRANSCRIPT_OUTPUTS = ["transcript", "timestamps", "srt", "vtt", "json"];
const OUTPUT_LABELS = {
  transcript: "Plain text", timestamps: "Timestamped text", srt: "SRT subtitles",
  vtt: "VTT subtitles", json: "JSON",
};

const state = {
  status: null,
  srcMode: "link",
  uploadedPath: null,
  selectedTemplates: new Set(),
  selectedOutputs: new Set(),
  jobs: [],
  currentJob: null,
  currentFile: null,
  pollTimer: null,
};

// ---------------------------------------------------------------- API
async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { "X-Reelscribe-Token": TOKEN, ...(opts.body && typeof opts.body === "string"
      ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) },
  });
  const type = res.headers.get("Content-Type") || "";
  const data = type.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error((data && data.error) || `HTTP ${res.status}`);
  return data;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const child of children) if (child != null) node.append(child);
  return node;
}

function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < units.length - 1);
  return `${n.toFixed(n < 10 ? 1 : 0)} ${units[i]}`;
}

function fmtTime(ts) {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function fmtDuration(sec) {
  sec = Math.max(0, Math.round(sec));
  const m = Math.floor(sec / 60), s = sec % 60;
  return m ? `${m}m ${s}s` : `${s}s`;
}

// ------------------------------------------------------------ markdown
// Escape first, then add formatting: model output can never inject HTML.
function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function inline(text) {
  let s = escapeHtml(text);
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
}

function renderMarkdown(src) {
  src = src.replace(/<!--[\s\S]*?-->\s*/g, "");
  const lines = src.replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let i = 0;
  const isTableSep = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);
  const cells = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      const buf = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre><code>${escapeHtml(buf.join("\n"))}</code></pre>`);
      continue;
    }
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
    if (/^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(line)) { out.push("<hr>"); i++; continue; }
    if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const head = cells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
      out.push("<table><thead><tr>" + head.map((c) => `<th>${inline(c)}</th>`).join("") +
        "</tr></thead><tbody>" + rows.map((r) => "<tr>" + r.map((c) => `<td>${inline(c)}</td>`).join("") +
        "</tr>").join("") + "</tbody></table>");
      continue;
    }
    if (/^\s*>/.test(line)) {
      const buf = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${inline(buf.join(" "))}</blockquote>`);
      continue;
    }
    const li = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
    if (li) {
      const ordered = /\d/.test(li[2]);
      const items = [];
      while (i < lines.length) {
        const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
        if (m) { items.push({ depth: m[1].length >= 2, text: m[3] }); i++; }
        else if (lines[i].trim() && /^\s{2,}/.test(lines[i]) && items.length) {
          items[items.length - 1].text += " " + lines[i].trim(); i++;
        } else break;
      }
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>` + items.map((it) =>
        `<li${it.depth ? ' class="nested"' : ""}>${inline(it.text.replace(/^\[( |x)\]\s*/i, (_, x) => x.trim() ? "☑ " : "☐ "))}</li>`
      ).join("") + `</${tag}>`);
      continue;
    }
    if (!line.trim()) { i++; continue; }
    const buf = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\s*>|\s*([-*+]|\d+[.)])\s)/.test(lines[i])
           && !(lines[i].includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1]))) {
      buf.push(lines[i++]);
    }
    out.push(`<p>${buf.map(inline).join("<br>")}</p>`);
  }
  return out.join("\n");
}

// ------------------------------------------------------------- status
function renderStatus() {
  const s = state.status;
  $("#version").textContent = `v${s.version}`;
  const chips = $("#status-chips");
  chips.replaceChildren();
  const chip = (cls, label) => el("span", { class: "chip-status" }, el("span", { class: `dot ${cls}` }), label);
  chips.append(chip(s.ffmpeg ? "ok" : "bad", s.ffmpeg ? "ffmpeg" : "ffmpeg missing"));
  for (const p of s.llms.filter((p) => ["anthropic", "openai", "gemini"].includes(p.name))) {
    const ready = p.sdk && p.key !== false;
    chips.append(chip(ready ? "ok" : "warn", { anthropic: "Claude", openai: "OpenAI", gemini: "Gemini" }[p.name]));
  }
}

function showSetup() {
  const s = state.status;
  const rows = [];
  const yes = (v) => (v === null ? "n/a" : v ? "✓" : "✗");
  rows.push(["ffmpeg", s.ffmpeg ? "installed" : "missing: brew install ffmpeg / apt install ffmpeg", ""]);
  for (const p of s.transcribers) rows.push([`transcriber: ${p.name}`, p.model || "", `SDK ${yes(p.sdk)}  key ${yes(p.key)}`]);
  for (const p of s.llms) rows.push([`reviewer: ${p.name}`, p.model || "", `SDK ${yes(p.sdk)}  key ${yes(p.key)}`]);
  const table = el("table", {}, ...rows.map((r) => el("tr", {}, ...r.map((c) => el("td", { text: c })))));
  const note = el("p", { class: "hint", text:
    "Keys come from ANTHROPIC_API_KEY, OPENAI_API_KEY and GEMINI_API_KEY or your reelscribe.yaml " +
    "(" + (s.config || "no config file") + "). Restart `reelscribe ui` after changing them. " +
    "Missing SDKs: pip install 'reelscribe[all]'." });
  openInfo("Setup", [table, note]);
}

function openInfo(title, nodes, onEdit) {
  $("#info-title").textContent = title;
  $("#info-body").replaceChildren(...nodes);
  const edit = $("#info-edit");
  edit.hidden = !onEdit;
  edit.onclick = onEdit ? () => { $("#info-dialog").close(); onEdit(); } : null;
  $("#info-dialog").showModal();
}

// --------------------------------------------------------------- form
function setSrcMode(mode) {
  state.srcMode = mode;
  document.querySelectorAll(".segmented button").forEach((b) =>
    b.setAttribute("aria-selected", String(b.dataset.src === mode)));
  document.querySelectorAll(".src-pane").forEach((p) => { p.hidden = p.dataset.pane !== mode; });
}

function detectLink() {
  const v = $("#src-link").value.trim();
  let hint = "Loom share links, Google Drive file links and direct media URLs.";
  if (/loom\.com\//i.test(v)) hint = "Loom video. The link must be viewable by anyone with it (or set LOOM_COOKIE).";
  else if (/drive\.google\.com|docs\.google\.com/i.test(v)) hint = "Google Drive file. Public links work as is; private files need `reelscribe auth gdrive`.";
  else if (/^https?:\/\//i.test(v)) hint = `Direct link. Files over ${state.status.stream_threshold_mb} MB stream audio only.`;
  $("#src-link-hint").textContent = hint;
}

function renderForm() {
  const s = state.status;
  const sel = $("#transcriber");
  sel.replaceChildren(...s.transcribers.map((p) => {
    const ready = p.sdk && p.key !== false;
    return el("option", { value: p.name, text: `${p.name}${ready ? "" : " (not set up)"}` });
  }));
  sel.value = s.defaults.transcriber;
  updateTranscriber();

  const list = $("#llm-list");
  list.replaceChildren(...s.llms.map((p) => {
    const ready = p.sdk && p.key !== false;
    const checked = s.defaults.llms.includes(p.name) && ready;
    const box = el("input", { type: "checkbox", value: p.name, checked, "aria-label": `Use ${p.name}` });
    const row = el("label", { class: `llm${ready ? "" : " off"}` },
      box,
      el("span", { class: "llm-name" }, p.name, ready ? null :
        el("span", { class: "badge warn", text: p.sdk ? "no key" : "no SDK" })),
      el("input", { type: "text", placeholder: p.model || "default", "data-model-for": p.name,
                    "aria-label": `${p.name} model`, autocomplete: "off" }));
    return row;
  }));

  renderTemplates();

  for (const o of s.defaults.outputs) if (TRANSCRIPT_OUTPUTS.includes(o)) state.selectedOutputs.add(o);
  if (!state.selectedOutputs.size) state.selectedOutputs.add("transcript");
  $("#outputs").replaceChildren(...TRANSCRIPT_OUTPUTS.map((o) => {
    const b = el("button", { type: "button", class: "chip", "aria-pressed": String(state.selectedOutputs.has(o)),
      text: OUTPUT_LABELS[o] });
    b.addEventListener("click", () => {
      if (o === "transcript") return; // the full transcript is always written
      state.selectedOutputs.has(o) ? state.selectedOutputs.delete(o) : state.selectedOutputs.add(o);
      b.setAttribute("aria-pressed", String(state.selectedOutputs.has(o)));
    });
    return b;
  }));
  $("#general-review").checked = s.defaults.outputs.includes("review");
  if (s.defaults.language) $("#language").value = s.defaults.language;
}

function updateTranscriber() {
  const p = state.status.transcribers.find((t) => t.name === $("#transcriber").value);
  $("#transcriber-model").placeholder = (p && p.model) || "default model";
  const warn = $("#transcriber-warn");
  const problems = [];
  if (p && !p.sdk) problems.push(`the SDK is not installed (pip install 'reelscribe[${p.type === "whisper" ? "whisper" : p.type}]')`);
  if (p && p.key === false) problems.push("no API key is set");
  if (!state.status.ffmpeg) problems.push("ffmpeg is missing (needed for most videos)");
  warn.hidden = !problems.length;
  warn.textContent = problems.length ? `Heads up: ${problems.join("; ")}.` : "";
}

function renderTemplates() {
  const s = state.status;
  if (!state.selectedTemplates.size) for (const t of s.defaults.templates) state.selectedTemplates.add(t);
  $("#template-chips").replaceChildren(...s.templates.map((t) => {
    const on = state.selectedTemplates.has(t.name);
    const chip = el("span", { class: "chip", role: "button", tabindex: "0", "aria-pressed": String(on),
      title: t.description || t.name }, t.name);
    const toggle = () => {
      state.selectedTemplates.has(t.name) ? state.selectedTemplates.delete(t.name) : state.selectedTemplates.add(t.name);
      chip.setAttribute("aria-pressed", String(state.selectedTemplates.has(t.name)));
    };
    chip.addEventListener("click", toggle);
    chip.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); toggle(); } });
    const peek = el("button", { type: "button", class: "peek", "aria-label": `Preview ${t.name}`, text: "ⓘ" });
    peek.addEventListener("click", (e) => { e.stopPropagation(); previewTemplate(t.name); });
    chip.append(peek);
    return chip;
  }));
}

async function previewTemplate(name) {
  try {
    const t = await api(`/api/templates/${encodeURIComponent(name)}`);
    const body = el("div", { class: "md" });
    body.innerHTML = renderMarkdown(t.body);
    const nodes = [];
    if (t.description) nodes.push(el("p", { class: "hint", text: t.description }));
    if (t.instructions) nodes.push(el("p", { class: "hint", text: `Instructions: ${t.instructions}` }));
    nodes.push(body);
    openInfo(`Template: ${t.name}`, nodes, () => openTemplateEditor(
      `${t.name}-custom`, t.raw || buildFrontMatter(t) + t.body));
  } catch (e) { alertError(e); }
}

function buildFrontMatter(t) {
  const lines = ["---", `name: ${t.name}-custom`];
  if (t.description) lines.push(`description: ${t.description}`);
  if (t.instructions) lines.push("instructions: |", ...t.instructions.split("\n").map((l) => `  ${l}`));
  lines.push("---", "");
  return lines.join("\n");
}

const TEMPLATE_STARTER = `---
description: What this review is for
instructions: |
  Extra guidance for the reviewer, e.g. "Quote people's exact words."
---
# {{title of the recording}}

## Summary
{{3-5 sentences}}

## Key points
- {{point}} ({{timestamp}})

## Action items
| Task | Owner | Due |
|---|---|---|
`;

function openTemplateEditor(name = "", content = TEMPLATE_STARTER) {
  $("#tpl-name").value = name;
  $("#tpl-content").value = content;
  $("#tpl-error").hidden = true;
  $("#template-dialog").showModal();
}

async function saveTemplate(e) {
  e.preventDefault();
  const name = $("#tpl-name").value.trim();
  const content = $("#tpl-content").value;
  try {
    const res = await api("/api/templates", { method: "POST", body: JSON.stringify({ name, content }) });
    state.status.templates = res.templates;
    state.selectedTemplates.add(name);
    renderTemplates();
    $("#template-dialog").close();
  } catch (err) {
    $("#tpl-error").textContent = err.message;
    $("#tpl-error").hidden = false;
  }
}

// ------------------------------------------------------------- upload
function uploadFile(file) {
  const progress = $("#upload-progress");
  const fill = $("#upload-fill");
  const label = $("#upload-label");
  progress.hidden = false;
  state.uploadedPath = null;
  fill.style.width = "0%";
  label.textContent = `Uploading ${file.name}…`;
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/upload?filename=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader("X-Reelscribe-Token", TOKEN);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const pct = (100 * e.loaded) / e.total;
      fill.style.width = `${pct}%`;
      label.textContent = `${file.name}: ${fmtBytes(e.loaded)} of ${fmtBytes(e.total)}`;
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch (_) { /* not JSON */ }
      if (xhr.status === 201) {
        state.uploadedPath = data.path;
        label.textContent = `${file.name} (${fmtBytes(data.size)}) ready`;
        resolve(data.path);
      } else {
        label.textContent = data.error || `Upload failed (HTTP ${xhr.status})`;
        reject(new Error(label.textContent));
      }
    };
    xhr.onerror = () => { label.textContent = "Upload failed"; reject(new Error("Upload failed")); };
    xhr.send(file);
  });
}

// ---------------------------------------------------------------- run
function formError(msg) {
  const box = $("#form-error");
  box.textContent = msg || "";
  box.hidden = !msg;
}

function alertError(err) {
  formError(err.message || String(err));
}

async function submitRun(e) {
  e.preventDefault();
  formError("");
  let source = "";
  if (state.srcMode === "link") source = $("#src-link").value.trim();
  else if (state.srcMode === "path") source = $("#src-path").value.trim();
  else source = state.uploadedPath || "";
  if (!source) {
    return formError(state.srcMode === "upload" ? "Choose a file and wait for the upload to finish."
      : "Add a video link or file path first.");
  }
  const llms = [...document.querySelectorAll("#llm-list input[type=checkbox]:checked")].map((b) => {
    const model = document.querySelector(`[data-model-for="${b.value}"]`).value.trim();
    return model ? `${b.value}:${model}` : b.value;
  });
  const templates = [...state.selectedTemplates];
  const general = $("#general-review").checked;
  if ((general || templates.length) && !llms.length) {
    return formError("Pick at least one reviewer, or untick the general review and templates for a transcript only.");
  }
  const outputs = [...state.selectedOutputs];
  if (general) outputs.push("review");
  if (templates.length) outputs.push("template-review");
  const tModel = $("#transcriber-model").value.trim();
  const body = {
    source,
    transcriber: tModel ? `${$("#transcriber").value}:${tModel}` : $("#transcriber").value,
    llms,
    templates,
    outputs,
    language: $("#language").value.trim(),
    review_language: $("#review-language").value.trim(),
    instructions: $("#instructions").value.trim(),
    no_cache: $("#no-cache").checked,
  };
  const btn = $("#run-btn");
  btn.disabled = true;
  try {
    const job = await api("/api/jobs", { method: "POST", body: JSON.stringify(body) });
    state.currentJob = job.id;
    state.currentFile = null;
    await refreshJobs();
  } catch (err) {
    alertError(err);
  } finally {
    btn.disabled = false;
  }
}

// --------------------------------------------------------------- jobs
async function refreshJobs() {
  try {
    state.jobs = await api("/api/jobs");
  } catch (err) { return; }
  renderJobList();
  if (state.currentJob) await showJob(state.currentJob);
  schedulePoll();
}

function schedulePoll() {
  clearTimeout(state.pollTimer);
  const active = state.jobs.some((j) => j.status === "running" || j.status === "queued");
  if (active) state.pollTimer = setTimeout(refreshJobs, 1500);
}

function renderJobList() {
  const list = $("#job-list");
  $("#empty-state").hidden = state.jobs.length > 0;
  list.replaceChildren(...state.jobs.map((j) => {
    const item = el("li", { class: "job", tabindex: "0", "aria-current": String(j.id === state.currentJob) },
      el("span", { class: "job-title", text: j.title || j.source }),
      el("span", { class: "job-meta", text: `${fmtTime(j.created)} · ${shortSource(j.source)}` }),
      el("span", { class: `pill ${j.status}`, text: j.status }));
    const open = () => { state.currentJob = j.id; state.currentFile = null; renderJobList(); showJob(j.id); };
    item.addEventListener("click", open);
    item.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
    return item;
  }));
}

function shortSource(src) {
  if (/loom\.com/.test(src)) return "Loom";
  if (/google\.com/.test(src)) return "Google Drive";
  if (/^https?:/.test(src)) { try { return new URL(src).hostname; } catch (_) { return src; } }
  return src.split(/[\\/]/).pop();
}

function fileLabel(f) {
  const n = f.name;
  if (n === "transcript.txt") return "Transcript";
  if (n === "review.md") return "General review";
  let m = n.match(/^review\.(.+)\.md$/);
  if (m) return `Review: ${m[1]}`;
  if (n === "transcript.timestamps.txt") return "Timestamps";
  if (n === "run.json") return "run.json";
  m = n.match(/^transcript\.(\w+)$/);
  return m ? m[1].toUpperCase() : n;
}

function fileOrder(f) {
  const n = f.name;
  if (n === "review.md") return 0;
  if (/^review\./.test(n)) return 1;
  if (n === "transcript.txt") return 2;
  if (n === "run.json") return 9;
  return 5;
}

async function showJob(id) {
  let job;
  try { job = await api(`/api/jobs/${id}`); } catch (err) { return; }
  $("#viewer").hidden = false;
  $("#viewer-title").textContent = job.title || job.source;
  const elapsed = (job.finished || Date.now() / 1000) - job.created;
  $("#viewer-meta").textContent = [job.source, fmtDuration(elapsed), job.out_dir].filter(Boolean).join(" · ");
  const pill = $("#viewer-status");
  pill.className = `pill ${job.status}`;
  pill.textContent = job.status;
  const cancel = $("#cancel-btn");
  cancel.hidden = !(job.status === "running" || job.status === "queued");
  cancel.onclick = async () => { await api(`/api/jobs/${id}/cancel`, { method: "POST", body: "{}" }); refreshJobs(); };

  const log = $("#log");
  log.replaceChildren(...job.log.map((l) => el("li", {}, el("span", { text: `${l.t}s` }), l.msg)));
  $("#log-summary").textContent = job.log.length ? `Progress: ${job.log[job.log.length - 1].msg}` : "Progress";
  if (job.status === "running") { $("#log-box").open = true; log.scrollTop = log.scrollHeight; }

  const errs = [];
  if (job.error) errs.push(job.error);
  for (const [k, v] of Object.entries(job.errors || {})) errs.push(`${k}: ${v}`);
  $("#viewer-error").textContent = errs.join("\n");
  $("#viewer-error").hidden = !errs.length;

  const files = [...job.files].sort((a, b) => fileOrder(a) - fileOrder(b));
  const tabs = $("#file-tabs");
  tabs.replaceChildren(...files.map((f) => {
    const t = el("button", { type: "button", role: "tab", class: "tab", "aria-selected": String(f.name === state.currentFile),
      text: fileLabel(f) });
    t.addEventListener("click", () => { state.currentFile = f.name; showJob(id); });
    return t;
  }));
  if (!files.length) {
    $("#file-toolbar").hidden = true;
    delete $("#file-view").dataset.loaded;
    $("#file-view").replaceChildren(el("p", { class: "hint", text:
      job.status === "running" || job.status === "queued" ? "Working… results appear here when ready." : "No files." }));
    return;
  }
  if (!state.currentFile || !files.some((f) => f.name === state.currentFile)) {
    state.currentFile = files[0].name;
    tabs.querySelectorAll(".tab").forEach((t, i) => t.setAttribute("aria-selected", String(i === 0)));
  }
  await showFile(job, files.find((f) => f.name === state.currentFile));
}

async function showFile(job, file) {
  const view = $("#file-view");
  if (view.dataset.loaded === `${job.id}/${file.name}`) return;
  const url = `/api/jobs/${job.id}/files/${encodeURIComponent(file.name)}`;
  let text;
  try { text = await api(url); } catch (err) { view.textContent = err.message; return; }
  if (typeof text !== "string") text = JSON.stringify(text, null, 2);
  view.dataset.loaded = `${job.id}/${file.name}`;
  if (file.name.endsWith(".md")) {
    const div = el("div", { class: "md" });
    div.innerHTML = renderMarkdown(text);
    view.replaceChildren(div);
  } else {
    view.replaceChildren(el("pre", { class: "plain", text }));
  }
  $("#file-toolbar").hidden = false;
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  $("#file-meta").textContent = `${file.name} · ${fmtBytes(file.size)} · ${words.toLocaleString()} words`;
  const dl = $("#download-btn");
  dl.href = `${url}?download=1&token=${encodeURIComponent(TOKEN)}`;
  dl.setAttribute("download", file.name);
  $("#copy-btn").onclick = async () => {
    try { await navigator.clipboard.writeText(text); $("#copy-btn").textContent = "Copied"; }
    catch (_) { $("#copy-btn").textContent = "Copy failed"; }
    setTimeout(() => { $("#copy-btn").textContent = "Copy"; }, 1500);
  };
}

// --------------------------------------------------------------- init
function bind() {
  document.querySelectorAll(".segmented button").forEach((b) =>
    b.addEventListener("click", () => setSrcMode(b.dataset.src)));
  $("#src-link").addEventListener("input", detectLink);
  $("#transcriber").addEventListener("change", updateTranscriber);
  $("#run-form").addEventListener("submit", submitRun);
  $("#new-template").addEventListener("click", () => openTemplateEditor());
  $("#template-form").addEventListener("submit", saveTemplate);
  $("#tpl-cancel").addEventListener("click", () => $("#template-dialog").close());
  $("#info-close").addEventListener("click", () => $("#info-dialog").close());
  $("#status-chips").addEventListener("click", showSetup);

  const fileInput = $("#src-file");
  fileInput.addEventListener("change", () => {
    if (fileInput.files[0]) uploadFile(fileInput.files[0]).catch(() => {});
  });
  const dz = $("#dropzone");
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
  dz.addEventListener("drop", (e) => {
    const f = e.dataTransfer.files[0];
    if (f) uploadFile(f).catch(() => {});
  });
}

async function init() {
  bind();
  try {
    state.status = await api("/api/status");
  } catch (err) {
    formError(`Could not reach the reelscribe server: ${err.message}`);
    return;
  }
  renderStatus();
  renderForm();
  await refreshJobs();
}

document.addEventListener("DOMContentLoaded", init);
