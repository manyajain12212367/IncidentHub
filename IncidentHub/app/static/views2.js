'use strict';
/* =============================== ARTIFACTS =============================== */
let PENDING = [];
ACT.noop = () => {};
function uploadPanel(fixed) {
  PENDING = [];
  return html`<div id="up" data-inc="${fixed || ''}">
    <label class="drop" id="dz" for="up-file">${icon('up', 30)}<span>Drag and drop files here, or click to choose</span><span class="small">Screenshots (PNG, JPG, WebP), PDFs, logs, text and other evidence · executables and scripts are blocked</span></label>
    <input id="up-file" type="file" multiple data-change="up-pick"><div id="up-list" class="small" style="margin:10px 0"></div>
    <div class="fgrid">
      ${fixed ? '' : html`<label class="f">Incident ID <span class="req">*</span><input id="up-inc" list="dl-inc" placeholder="Type or pick an Incident ID" autocomplete="off"><datalist id="dl-inc">${S.facets.incidents.map(i => html`<option value="${i.incident_id}"></option>`)}</datalist></label>`}
      <label class="f">Title <span class="small">(optional, applied to every file)</span><input id="up-title"></label>
      <label class="f">Tags<input id="up-tags" placeholder="screenshot, process-tree"></label>
      <label class="f wide">Description<textarea id="up-desc" style="min-height:64px"></textarea></label></div>
    <div class="row" style="margin-top:14px;justify-content:flex-end"><button class="btn primary" data-act="up-go">${icon('up', 18)} Upload</button></div></div>`;
}
function renderPending() {
  const l = $('#up-list'); if (!l) return;
  l.innerHTML = val(PENDING.length ? html`${PENDING.map((f, i) => html`<span class="tag">${f.name} · ${bytes(f.size)} <a href="#" data-act="up-rm" data-i="${i}" style="color:var(--coral)">remove</a></span>`)}` : '');
}
CHG['up-pick'] = t => { PENDING.push(...t.files); t.value = ''; renderPending(); };
ACT['up-rm'] = (t, e) => { e.preventDefault(); PENDING.splice(Number(t.dataset.i), 1); renderPending(); };
for (const ev of ['dragenter', 'dragover']) document.addEventListener(ev, e => { const z = e.target.closest && e.target.closest('#dz'); if (z) { e.preventDefault(); z.classList.add('over'); } else if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
document.addEventListener('dragleave', e => { const z = e.target.closest && e.target.closest('#dz'); if (z) z.classList.remove('over'); });
document.addEventListener('drop', e => {
  const z = e.target.closest && e.target.closest('#dz');
  if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault();   // never let the browser open a dropped file
  if (z) { z.classList.remove('over'); PENDING.push(...e.dataTransfer.files); renderPending(); }
});
ACT['up-go'] = async t => {
  const box = $('#up'), inc = box.dataset.inc || $('#up-inc').value.trim();
  if (!inc) return toast('Choose the Incident ID these files belong to', 'bad');
  if (!PENDING.length) return toast('Add at least one file first', 'bad');
  const fd = new FormData();
  fd.append('incident', inc); fd.append('title', $('#up-title').value); fd.append('tags', $('#up-tags').value); fd.append('description', $('#up-desc').value);
  PENDING.forEach(f => fd.append('files', f));
  t.disabled = true; t.textContent = 'Uploading…';
  try {
    const r = await api('/artifacts', { method: 'POST', form: fd });
    if (r.saved.length) toast(`${r.saved.length} file(s) uploaded`);
    r.rejected.forEach(x => toast(`${x.name}: ${x.reason}`, 'bad'));
    PENDING = []; route();
  } finally { t.disabled = false; }
};

async function loadArtifacts(params, sel, compact) {
  const arts = await api('/artifacts?' + qs(params)).catch(e => { fail(e); return []; });
  S.arts = arts;
  const box = $(sel); if (!box) return;
  box.innerHTML = val(arts.length ? html`<div class="agrid">${arts.map(a => html`
    <div class="art" data-act="art-open" data-id="${a.id}"><div class="thumb">${a.kind === 'image' ? html`<img src="/api/artifacts/${a.id}/file" loading="lazy" alt="${a.title}">` : html`<div style="text-align:center">${icon(a.kind === 'pdf' ? 'sheet' : 'file', 34)}<div>.${a.ext || 'file'}</div></div>`}</div>
      <h4 title="${a.title}">${a.title}</h4><div class="small muted"><a href="#/ticket/${a.ticket_id}" data-act="noop">${a.incident_id}</a> · ${bytes(a.size)} · ${fmt(a.uploaded_at, false)}</div>
      ${a.tags ? html`<div>${tagList(a.tags)}</div>` : ''}
      <div class="row" style="gap:6px"><a class="btn sm icon" title="Download" href="/api/artifacts/${a.id}/file?download=1" data-act="noop">${icon('down', 15)}</a>
      <button class="btn sm icon" title="Edit details" data-act="art-edit" data-id="${a.id}">${icon('edit', 15)}</button><button class="btn sm icon danger" title="Delete" data-act="art-del" data-id="${a.id}">${icon('trash', 15)}</button></div></div>`)}</div>`
    : html`<div class="card"><div class="empty">${compact ? 'No artifacts for this ticket yet. Drop some screenshots above.' : 'No artifacts match. Upload evidence above.'}</div></div>`);
}
async function viewArtifacts() {
  await loadFacets();
  view(html`<h1>Artifacts</h1><p class="sub">Screenshots and evidence, stored on this laptop in one folder per Incident ID.</p>
    <div class="card" style="margin-bottom:20px"><h2>Upload evidence</h2>${uploadPanel('')}</div>
    <div class="row" style="margin-bottom:16px"><input type="search" id="art-q" placeholder="Search title, file name, tags, Incident ID" style="max-width:420px" data-input="art-q"></div><div id="art-box"></div>`);
  loadArtifacts({}, '#art-box');
}
INP['art-q'] = debounce(t => loadArtifacts({ q: t.value }, '#art-box'), 250);
const findArt = id => (S.arts || []).find(a => String(a.id) === String(id));
ACT['art-open'] = t => openViewer(findArt(t.dataset.id));
ACT['art-del'] = async t => {
  const a = findArt(t.dataset.id);
  if (!await confirmBox('Delete artifact?', `“${a.title}” will be removed from ${a.incident_id}. The file is moved to the “_trash” folder in your data directory.`, 'Delete', true)) return;
  await api('/artifacts/' + a.id, { method: 'DELETE' }); toast('Artifact deleted'); route();
};
ACT['art-edit'] = t => {
  const a = findArt(t.dataset.id);
  modal(html`<h2>Edit artifact details</h2><div class="fgrid"><label class="f wide">Title<input id="ae-title" value="${a.title}"></label><label class="f wide">Tags<input id="ae-tags" value="${a.tags}"></label>
    <label class="f wide">Description<textarea id="ae-desc">${a.description}</textarea></label></div><div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" data-act="overlay-close">Cancel</button><button class="btn primary" data-act="art-save" data-id="${a.id}">Save</button></div>`);
};
ACT['art-save'] = async t => { await api('/artifacts/' + t.dataset.id, { method: 'PATCH', body: { title: $('#ae-title').value, tags: $('#ae-tags').value, description: $('#ae-desc').value } }); closeModal(); toast('Saved'); route(); };

let VW = null;
function openViewer(a) {
  if (!a) return;
  const src = `/api/artifacts/${a.id}/file`;
  const inner = a.kind === 'image' ? html`<img id="vimg" src="${src}" alt="${a.title}" draggable="false">`
    : a.kind === 'pdf' ? html`<iframe src="${src}" title="${a.title}"></iframe>`
      : a.kind === 'text' ? html`<pre id="vtxt">Loading…</pre>`
        : html`<div class="card" style="text-align:center">${icon('file', 40)}<h3>${a.original_name}</h3><p class="muted">No preview for this file type. Download it to open it with a suitable program.</p></div>`;
  closeViewer();
  const v = document.createElement('div'); v.className = 'viewer'; v.id = 'viewer';
  v.innerHTML = val(html`<div class="bar"><b style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis">${a.title} <span style="opacity:.7;font-weight:600">· ${a.incident_id} · ${a.ext.toUpperCase()} · ${bytes(a.size)} · ${fmt(a.uploaded_at)}</span></b>
    ${a.kind === 'image' ? html`<button class="btn sm icon" title="Zoom out" data-act="vz" data-d="-1">${icon('zout', 18)}</button><button class="btn sm" data-act="vz" data-d="0">Reset</button><button class="btn sm icon" title="Zoom in" data-act="vz" data-d="1">${icon('zin', 18)}</button>` : ''}
    <a class="btn sm" href="${src}?download=1" data-act="noop">${icon('down', 16)} Download</a><button class="btn sm icon" title="Close" data-act="v-close">${icon('x', 18)}</button></div><div class="stage" id="stage">${inner}</div>`);
  document.body.append(v);
  VW = { s: 1, x: 0, y: 0 };
  if (a.kind === 'text') fetch(src, { credentials: 'same-origin' }).then(r => r.text()).then(t => { const p = $('#vtxt'); if (p) p.textContent = t.slice(0, 300000) + (t.length > 300000 ? '\n… (truncated; download for the full file)' : ''); });
}
function closeViewer() { const v = $('#viewer'); if (v) v.remove(); VW = null; }
function applyZoom() { const i = $('#vimg'); if (i && VW) i.style.transform = `translate(${VW.x}px,${VW.y}px) scale(${VW.s})`; }
ACT['v-close'] = closeViewer;
ACT.vz = t => { const d = Number(t.dataset.d); if (!VW) return; if (d === 0) VW = { s: 1, x: 0, y: 0 }; else VW.s = Math.min(8, Math.max(.25, VW.s * (d > 0 ? 1.25 : .8))); applyZoom(); };
document.addEventListener('wheel', e => { if (VW && e.target.closest('#stage') && $('#vimg')) { e.preventDefault(); VW.s = Math.min(8, Math.max(.25, VW.s * (e.deltaY < 0 ? 1.12 : .89))); applyZoom(); } }, { passive: false });
let drag = null;
document.addEventListener('pointerdown', e => { if (VW && $('#vimg') && e.target.id === 'vimg') { drag = { x: e.clientX - VW.x, y: e.clientY - VW.y }; e.target.setPointerCapture(e.pointerId); } });
document.addEventListener('pointermove', e => { if (drag && VW) { VW.x = e.clientX - drag.x; VW.y = e.clientY - drag.y; applyZoom(); } });
document.addEventListener('pointerup', () => { drag = null; });

/* =============================== REPORTS & EXPORT / IMPORT =============================== */
let IMP = null;
async function viewReports() {
  const st = await api('/storage');
  view(html`<h1>Reports &amp; export</h1><p class="sub">Move your data in and out of Excel. Everything is exported, regardless of any filters you used.</p>
  <div class="grid g2"><div class="card"><h2>${icon('down', 20)} Export</h2><p class="muted">${st.tickets} tickets and ${st.artifacts} artifacts are ready to export. Screenshots are never embedded in Excel; they go into a ZIP organized by Incident ID.</p>
    <div class="grid" style="gap:12px"><a class="btn primary" href="/api/export/excel" download data-act="noop">${icon('sheet', 18)} Export Excel only (.xlsx)</a>
    <a class="btn" href="/api/export/artifacts" download data-act="noop">${icon('folder', 18)} Export artifacts ZIP only</a>
    <button class="btn" data-act="export-both">${icon('down', 18)} Export both (two downloads)</button>
    <a class="btn mint" href="/api/export/package" download data-act="noop">${icon('box', 18)} Combined package (Excel + artifacts ZIP in one file)</a></div></div>
  <div class="card"><h2>${icon('up', 20)} Import from Excel</h2><div id="imp"></div></div></div>`);
  renderImport();
}
ACT['export-both'] = () => {
  for (const [i, u] of ['/api/export/excel', '/api/export/artifacts'].entries()) setTimeout(() => { const a = document.createElement('a'); a.href = u; a.download = ''; document.body.append(a); a.click(); a.remove(); }, i * 700);
};
function renderImport() {
  const box = $('#imp'); if (!box) return;
  if (!IMP) { box.innerHTML = val(html`<p class="muted">Choose an <b>.xlsx</b> workbook (CSV is not accepted). You’ll see a preview and can fix column mapping before anything is saved.</p>
    <label class="drop" for="imp-file">${icon('sheet', 30)}<span>Click to choose an Excel file</span></label><input id="imp-file" type="file" accept=".xlsx" data-change="imp-pick">`); return; }
  const s = IMP.summary, can = !s.missing_columns.length && (s.new > 0 || (s.duplicates > 0 && IMP.mode === 'update'));
  const colOpts = f => html`<option value="">— not mapped —</option>${IMP.headers.map(h => html`<option value="${h.idx}" ${IMP.mapping[f] === h.idx ? raw('selected') : ''}>${h.name}</option>`)}`;
  box.innerHTML = val(html`
    <div class="row">${IMP.sheets.length > 1 ? html`<label class="f">Sheet<select data-change="imp-sheet">${optList(IMP.sheets, IMP.sheet)}</select></label>` : ''}
      <label class="f" style="width:130px">Header row<input type="number" min="1" value="${IMP.header_row + 1}" data-change="imp-hdr"></label></div>
    <div class="kpi" style="margin:14px 0"><div><b>${s.total}</b>rows found</div><div><b style="color:var(--mint)">${s.new}</b>new tickets</div><div><b style="color:var(--sun)">${s.duplicates}</b>duplicate IDs</div><div><b style="color:var(--coral)">${s.invalid}</b>with problems</div></div>
    ${s.missing_columns.length ? html`<div class="warn" style="margin-bottom:12px">Map these required columns before importing: <b>${s.missing_columns.join(', ')}</b></div>` : ''}
    <details ${s.missing_columns.length ? raw('open') : ''}><summary style="cursor:pointer;font-weight:800;margin-bottom:10px">Column mapping</summary><div class="fgrid">
      ${S.meta.fields.map(f => html`<label class="f">${f.label}${S.meta.required.includes(f.key) ? html` <span class="req">*</span>` : ''}<select data-change="imp-map" data-f="${f.key}">${colOpts(f.key)}</select></label>`)}</div></details>
    <h3 style="margin-top:16px">Preview <span class="muted small">(problems first)</span></h3>
    <div class="tbl-wrap" style="max-height:300px"><table><thead><tr><th>Row</th><th>Incident ID</th><th>Result</th><th>Details</th></tr></thead><tbody>
      ${IMP.rows.map(r => html`<tr><td>${r.row}</td><td><b>${r.incident_id || '—'}</b><div class="small muted clip">${r.description}</div></td>
        <td><span class="pill" style="--c:${r.status === 'new' ? '#3fc597' : r.status === 'duplicate' ? '#e8b52e' : '#ff5f5f'}"><i></i>${r.status === 'new' ? 'New' : r.status === 'duplicate' ? 'Already exists' : 'Problem'}</span></td>
        <td class="small">${Object.entries(r.errors).map(([k, v]) => `${S.meta.labelMap[k] || k}: ${v}`).join(' · ') || (r.status === 'duplicate' ? 'Incident ID is already in the database' : '')}</td></tr>`)}</tbody></table></div>
    ${s.duplicates ? html`<div class="card flat" style="margin-top:14px"><b>${s.duplicates} Incident ID(s) already exist. What should happen to them?</b>
      <div class="grid" style="gap:8px;margin-top:10px"><label class="row"><input type="radio" name="dup" value="skip" data-change="imp-mode" ${IMP.mode === 'skip' ? raw('checked') : ''}> Skip duplicate records</label>
      <label class="row"><input type="radio" name="dup" value="update" data-change="imp-mode" ${IMP.mode === 'update' ? raw('checked') : ''}> Update existing tickets (only non-empty cells overwrite; you’ll confirm first)</label>
      <label class="row"><input type="radio" name="dup" value="cancel" data-change="imp-mode"> Cancel the import</label></div></div>` : ''}
    <div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" data-act="imp-cancel">Cancel import</button>
      <button class="btn primary" data-act="imp-go" ${can ? '' : raw('disabled')}>Import ${s.new} new${IMP.mode === 'update' && s.duplicates ? ` + update ${s.duplicates}` : ''}</button></div>
    <p class="small muted">A safety backup is created automatically right before importing. Rows with problems are skipped.</p>`);
}
async function impReanalyze(extra = {}) {
  const r = await api('/import/analyze', { method: 'POST', body: { token: IMP.token, sheet: IMP.sheet, header_row: IMP.header_row, mapping: IMP.mapping, ...extra } });
  IMP = { ...IMP, ...r }; renderImport();
}
CHG['imp-pick'] = async t => {
  const f = t.files[0]; if (!f) return;
  if (!f.name.toLowerCase().endsWith('.xlsx')) return toast('Only .xlsx files can be imported', 'bad');
  const fd = new FormData(); fd.append('file', f);
  const r = await api('/import/preview', { method: 'POST', form: fd });
  IMP = { ...r, mode: 'skip' }; renderImport();
};
CHG['imp-sheet'] = t => impReanalyze({ sheet: t.value, header_row: null, mapping: null });
CHG['imp-hdr'] = t => impReanalyze({ header_row: Math.max(0, Number(t.value) - 1), mapping: null });
CHG['imp-map'] = t => { if (t.value === '') delete IMP.mapping[t.dataset.f]; else IMP.mapping[t.dataset.f] = Number(t.value); return impReanalyze(); };
CHG['imp-mode'] = t => { if (t.value === 'cancel') return ACT['imp-cancel'](); IMP.mode = t.value; renderImport(); };
ACT['imp-cancel'] = async () => { if (IMP) await api('/import/' + IMP.token, { method: 'DELETE' }).catch(() => {}); IMP = null; renderImport(); toast('Import cancelled — nothing was changed'); };
ACT['imp-go'] = async () => {
  const body = { token: IMP.token, sheet: IMP.sheet, header_row: IMP.header_row, mapping: IMP.mapping, mode: IMP.mode };
  if (IMP.mode === 'update' && IMP.summary.duplicates) {
    if (!await confirmBox('Update existing tickets?', `${IMP.summary.duplicates} existing ticket(s) will be updated with the non-empty values from the file. Each change is recorded in the ticket’s activity history, and a backup is taken first.`, 'Update tickets')) return;
    body.confirm_update = true;
  }
  const r = await api('/import/commit', { method: 'POST', body });
  IMP = null; await loadFacets(); renderImport();
  $('#imp').insertAdjacentHTML('afterbegin', val(html`<div class="warn" style="margin-bottom:14px;background:color-mix(in srgb,var(--mint) 25%,transparent)"><b>Import finished.</b> ${r.created} created · ${r.updated} updated · ${r.skipped} skipped · ${r.invalid} rows with problems skipped.</div>`));
};

/* =============================== QUICK NOTES =============================== */
async function viewNotes() {
  const notes = await api('/notes');
  view(html`<div class="row between"><div><h1>Quick notes</h1><p class="sub">Jot things down before they’re a ticket. Convert a note when you’re ready.</p></div><button class="btn primary" data-act="note-new">${icon('plus', 18)} New note</button></div>
    ${notes.length ? html`<div class="grid g3">${notes.map(n => html`<div class="card"><h3>${n.title || 'Untitled note'}</h3><div class="prose small" style="max-height:160px;overflow:auto">${n.body}</div>
      <p class="small muted">${fmt(n.updated_at)}${n.incident_id ? html` · converted to <a href="#/ticket/${n.ticket_id}">${n.incident_id}</a>` : ''}</p>
      <div class="row"><button class="btn sm primary" data-act="note-convert" data-id="${n.id}">Convert to ticket</button><button class="btn sm" data-act="note-edit" data-id="${n.id}" data-t="${n.title}" data-b="${n.body}">Edit</button><button class="btn sm icon danger" data-act="note-del" data-id="${n.id}" title="Delete">${icon('trash', 14)}</button></div></div>`)}</div>`
      : html`<div class="card"><div class="empty">No notes yet. Capture a quick thought with “New note”.</div></div>`}`);
}
const noteForm = (id = '', t = '', b = '') => modal(html`<h2>${id ? 'Edit note' : 'New note'}</h2><label class="f">Title<input id="nt-t" value="${t}"></label><label class="f" style="margin-top:12px">Note<textarea id="nt-b" style="min-height:160px">${b}</textarea></label>
  <div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" data-act="overlay-close">Cancel</button><button class="btn primary" data-act="note-save2" data-id="${id}">Save note</button></div>`);
ACT['note-new'] = () => noteForm();
ACT['note-edit'] = t => noteForm(t.dataset.id, t.dataset.t, t.dataset.b);
ACT['note-save2'] = async t => {
  const body = { title: $('#nt-t').value, body: $('#nt-b').value };
  await api(t.dataset.id ? '/notes/' + t.dataset.id : '/notes', { method: t.dataset.id ? 'PUT' : 'POST', body });
  closeModal(); toast('Note saved'); route();
};
ACT['note-del'] = async t => { if (await confirmBox('Delete note?', 'This cannot be undone.', 'Delete', true)) { await api('/notes/' + t.dataset.id, { method: 'DELETE' }); route(); } };
ACT['note-convert'] = t => go('#/new?note=' + t.dataset.id);

/* =============================== SETTINGS =============================== */
async function viewSettings() {
  const [s, st, backups, tpls] = await Promise.all([api('/settings'), api('/storage'), api('/backups'), api('/templates')]);
  S.settings = s; S.tplCache = tpls;
  const th = [['light', 'Light'], ['dark', 'Dark'], ['system', 'Match my computer']];
  view(html`<h1>Settings</h1><p class="sub">Everything here stays on this laptop.</p>
  <div class="grid g2">
  <div class="card"><h2>Appearance</h2><div class="chips">${th.map(([v, l]) => html`<button class="chipbtn ${s.theme === v ? 'on' : ''}" data-act="theme" data-v="${v}">${l}</button>`)}</div></div>
  <div class="card"><h2>Application</h2><dl class="kv"><div><dt>Version</dt><dd>${st.version}</dd></div><div><dt>Network</dt><dd>127.0.0.1 only · no telemetry</dd></div>
    <div class="wide"><dt>Data directory</dt><dd class="mono">${st.data_dir}</dd></div></dl></div>

  <div class="card" style="grid-column:1/-1"><h2>Data management</h2>
    <div class="kpi"><div><b>${st.tickets}</b>tickets</div><div><b>${st.artifacts}</b>artifacts</div><div><b>${bytes(st.db_size)}</b>database</div><div><b>${bytes(st.artifacts_size)}</b>artifact storage</div><div><b>${bytes(st.backups_size)}</b>backups</div></div>
    <dl class="kv" style="margin:16px 0"><div class="wide"><dt>Database</dt><dd class="mono">${st.database_path}</dd></div><div class="wide"><dt>Artifacts (one folder per Incident ID)</dt><dd class="mono">${st.artifacts_path}</dd></div><div class="wide"><dt>Backups</dt><dd class="mono">${st.backups_path}</dd></div></dl>
    <div class="row"><button class="btn primary" data-act="bk-now">${icon('box', 18)} Create backup now</button>
      <label class="btn" for="bk-file">${icon('restore', 18)} Restore from backup file…</label><input id="bk-file" type="file" accept=".zip" data-change="bk-upload">
      <button class="btn" data-act="nav" data-to="#/reports">${icon('down', 18)} Export all data</button></div>
    <h3 style="margin-top:22px">Backups</h3>
    ${backups.length ? html`<div class="tbl-wrap"><table><thead><tr><th>File</th><th>Created</th><th>Type</th><th>Size</th><th></th></tr></thead><tbody>${backups.map(b => html`<tr><td class="mono">${b.name}</td><td class="small">${fmt(b.created)}</td><td>${b.reason}</td><td>${bytes(b.size)}</td>
      <td><div class="row" style="gap:6px;flex-wrap:nowrap"><a class="btn sm" href="/api/backups/${b.name}/download" data-act="noop">Download</a><button class="btn sm coral" data-act="bk-restore" data-n="${b.name}">Restore</button></div></td></tr>`)}</tbody></table></div>` : html`<p class="muted">No backups yet.</p>`}
    <h3 style="margin-top:22px">Backup behavior</h3><div class="fgrid">
      <label class="f">Automatic backups<select id="bk-auto"><option value="1" ${s.backup_auto === '1' ? raw('selected') : ''}>On</option><option value="0" ${s.backup_auto === '0' ? raw('selected') : ''}>Off</option></select></label>
      <label class="f">Every (hours)<input id="bk-int" type="number" min="1" value="${s.backup_interval_hours}"></label>
      <label class="f">Backups to keep (min 3)<input id="bk-keep" type="number" min="3" value="${s.backup_keep}"></label>
      <label class="f">Include artifacts<select id="bk-art"><option value="1" ${s.backup_include_artifacts === '1' ? raw('selected') : ''}>Yes</option><option value="0" ${s.backup_include_artifacts === '0' ? raw('selected') : ''}>No (database only)</option></select></label>
      <label class="f wide">Also copy backups to another folder <span class="small">(e.g. an external drive; leave empty to skip)</span><input id="bk-extra" value="${s.extra_backup_dir}" placeholder="D:\\IncidentHub_Backups"></label></div>
    <div class="row" style="margin-top:12px"><button class="btn primary" data-act="bk-save">Save backup settings</button></div></div>

  <div class="card"><h2>Security</h2>
    <p class="muted small">The optional PIN stops someone from <b>using the app</b> while you’re away. It does <b>not</b> encrypt the database or artifacts on disk. For that, turn on full-disk encryption (BitLocker on Windows, FileVault on macOS).</p>
    <div class="row"><button class="btn primary" data-act="pin-set">${icon('lock', 16)} ${S.auth.pin_enabled ? 'Change PIN' : 'Set a PIN'}</button>
      ${S.auth.pin_enabled ? html`<button class="btn" data-act="lock-now">Lock now</button><button class="btn coral" data-act="pin-remove">Remove PIN</button>` : ''}</div>
    <label class="f" style="margin-top:16px;max-width:280px">Auto-lock after idle minutes <span class="small">(0 = never; needs a PIN)</span><input id="lock-min" type="number" min="0" value="${s.lock_minutes}" data-change="lock-save"></label></div>
  <div class="card"><h2>Uploads</h2><div class="fgrid"><label class="f">Max file size (MB)<input id="up-max" type="number" min="1" value="${s.max_upload_mb}"></label>
    <label class="f wide">Allowed file extensions<textarea id="up-ext" style="min-height:70px">${s.allowed_ext}</textarea></label></div>
    <p class="small muted">Executables, scripts, HTML and SVG are always blocked. Uploaded files are never run.</p><button class="btn primary" data-act="up-save">Save upload settings</button></div>

  <div class="card" style="grid-column:1/-1"><div class="row between"><h2>Ticket templates</h2><button class="btn sm primary" data-act="tpl-edit" data-id="">${icon('plus', 16)} New template</button></div>
    <p class="muted small">Templates pre-fill category, severity, tags, note prompts and a checklist. They never fill in incident-specific details.</p>
    ${tpls.map(t => html`<div class="check"><span><b>${t.name}</b> <span class="muted small">${t.category || ''} · ${(t.checklist || []).length} checklist items</span></span><button class="btn sm" data-act="tpl-edit" data-id="${t.id}">Edit</button><button class="btn sm icon danger" data-act="tpl-del" data-id="${t.id}" title="Delete">${icon('trash', 14)}</button></div>`)}</div></div>`);
}
async function saveTheme(v) { await api('/settings', { method: 'PUT', body: { theme: v } }); applyTheme(v); }
function applyTheme(v) {
  try { localStorage.setItem('ih_theme', v); } catch { /* ignore */ }
  document.documentElement.setAttribute('data-theme', v === 'system' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : v);
  S.settings.theme = v;
}
ACT.theme = async t => { await saveTheme(t.dataset.v); route(); };
ACT['bk-now'] = async t => { t.disabled = true; const r = await api('/backups', { method: 'POST' }); toast(`Backup created (${bytes(r.size)})`); route(); };
ACT['bk-restore'] = async t => {
  if (!await confirmBox('Restore this backup?', `This replaces ALL current tickets and artifacts with the contents of ${t.dataset.n}. A safety backup of your current data is created first.`, 'Restore backup', true)) return;
  const r = await api('/backups/restore', { method: 'POST', body: { name: t.dataset.n, confirm: true } });
  toast(`Restored. Safety copy: ${r.safety_backup}`); await boot(true);
};
CHG['bk-upload'] = async t => {
  const f = t.files[0]; if (!f) return;
  if (!await confirmBox('Restore from this file?', `This replaces ALL current tickets and artifacts with the contents of ${f.name}. A safety backup of your current data is created first.`, 'Restore backup', true)) { t.value = ''; return; }
  const fd = new FormData(); fd.append('file', f); fd.append('confirm', 'yes');
  const r = await api('/backups/restore-upload', { method: 'POST', form: fd });
  toast(`Restored. Safety copy: ${r.safety_backup}`); await boot(true);
};
ACT['bk-save'] = async () => {
  await api('/settings', { method: 'PUT', body: { backup_auto: $('#bk-auto').value, backup_interval_hours: $('#bk-int').value, backup_keep: $('#bk-keep').value, backup_include_artifacts: $('#bk-art').value, extra_backup_dir: $('#bk-extra').value } });
  toast('Backup settings saved'); route();
};
ACT['up-save'] = async () => { await api('/settings', { method: 'PUT', body: { max_upload_mb: $('#up-max').value, allowed_ext: $('#up-ext').value } }); toast('Upload settings saved'); route(); };
CHG['lock-save'] = async t => { await api('/settings', { method: 'PUT', body: { lock_minutes: t.value } }); S.auth.lock_minutes = Number(t.value); toast('Auto-lock saved'); };
ACT['pin-set'] = () => modal(html`<h2>${S.auth.pin_enabled ? 'Change PIN' : 'Set a PIN'}</h2><div class="grid" style="gap:12px">
  ${S.auth.pin_enabled ? html`<label class="f">Current PIN<input id="pin-cur" type="password" autocomplete="off"></label>` : ''}
  <label class="f">New PIN (at least 4 characters)<input id="pin-new" type="password" autocomplete="off"></label></div>
  <p class="small muted">If you forget the PIN, restore access by stopping IncidentHub and removing the pin_hash setting (see the README). Your data is not lost.</p>
  <div class="row" style="justify-content:flex-end"><button class="btn" data-act="overlay-close">Cancel</button><button class="btn primary" data-act="pin-save">Save PIN</button></div>`);
ACT['pin-save'] = async () => {
  await api('/auth/set-pin', { method: 'POST', body: { pin: $('#pin-new').value, current_pin: ($('#pin-cur') || {}).value || '' } });
  S.auth.pin_enabled = true; closeModal(); toast('PIN saved'); await boot(true);
};
ACT['pin-remove'] = () => modal(html`<h2>Remove PIN</h2><label class="f">Current PIN<input id="pin-cur" type="password" autocomplete="off"></label>
  <div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" data-act="overlay-close">Cancel</button><button class="btn coral" data-act="pin-remove-go">Remove PIN</button></div>`);
ACT['pin-remove-go'] = async () => { await api('/auth/set-pin', { method: 'POST', body: { pin: '', current_pin: $('#pin-cur').value } }); S.auth.pin_enabled = false; closeModal(); toast('PIN removed'); await boot(true); };
ACT['lock-now'] = async () => { await api('/auth/lock', { method: 'POST' }); showLock(); };

ACT['tpl-edit'] = t => {
  const x = (S.tplCache || []).find(v => String(v.id) === t.dataset.id) || { name: '', checklist: [] };
  modal(html`<h2>${t.dataset.id ? 'Edit template' : 'New template'}</h2><div class="fgrid">
    <label class="f wide">Name<input id="tp-name" value="${x.name}"></label><label class="f">Category<input id="tp-cat" value="${x.category || ''}"></label>
    <label class="f">Default severity<select id="tp-sev">${optList(S.meta.severities, x.severity || '', 'None')}</select></label>
    <label class="f wide">Tags<input id="tp-tags" value="${x.tags || ''}"></label><label class="f wide">Investigation prompts<textarea id="tp-notes">${x.investigation_notes || ''}</textarea></label>
    <label class="f wide">Recommendations<textarea id="tp-rec" style="min-height:60px">${x.recommendations || ''}</textarea></label>
    <label class="f wide">Checklist (one task per line)<textarea id="tp-chk">${(x.checklist || []).join('\n')}</textarea></label></div>
    <div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" data-act="overlay-close">Cancel</button><button class="btn primary" data-act="tpl-save" data-id="${t.dataset.id}">Save template</button></div>`, { wide: true });
};
ACT['tpl-save'] = async t => {
  const body = { name: $('#tp-name').value, category: $('#tp-cat').value, severity: $('#tp-sev').value, tags: $('#tp-tags').value, investigation_notes: $('#tp-notes').value, recommendations: $('#tp-rec').value, checklist: $('#tp-chk').value };
  await api(t.dataset.id ? '/templates/' + t.dataset.id : '/templates', { method: t.dataset.id ? 'PUT' : 'POST', body });
  closeModal(); toast('Template saved'); route();
};
ACT['tpl-del'] = async t => { if (await confirmBox('Delete template?', 'Existing tickets are not affected.', 'Delete', true)) { await api('/templates/' + t.dataset.id, { method: 'DELETE' }); route(); } };

/* =============================== LOCK SCREEN =============================== */
function showLock() {
  closeModal(); closeViewer();
  const l = $('#lock'); l.classList.remove('hidden');
  l.innerHTML = val(html`<div class="card" style="width:min(380px,92vw);text-align:center"><div class="logo brand" style="justify-content:center">${icon('shield', 40)}</div><h2>IncidentHub is locked</h2>
    <label class="f" style="text-align:left">PIN<input id="lock-pin" type="password" autocomplete="off" autofocus></label><div class="err-msg" id="lock-err" style="margin:8px 0"></div>
    <button class="btn primary" data-act="unlock" style="width:100%;justify-content:center">Unlock</button></div>`);
  setTimeout(() => { const i = $('#lock-pin'); i && i.focus(); }, 50);
}
ACT.unlock = async () => {
  try { await api('/auth/login', { method: 'POST', body: { pin: $('#lock-pin').value } }); $('#lock').classList.add('hidden'); S.lastActive = Date.now(); await boot(true); }
  catch (e) { if (e.status !== 401 || e.message !== 'Locked') $('#lock-err').textContent = e.message; }
};
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'lock-pin') ACT.unlock(); });
