'use strict';
const view = h => { $('#view').innerHTML = val(h); window.scrollTo({ top: 0 }); };
const go = h => { location.hash = h; };

async function loadFacets() { try { S.facets = await api('/facets'); } catch (e) { fail(e); } }

/* =============================== DASHBOARD =============================== */
function dashDates() {
  const r = S.dash.range, today = new Date();
  if (r === 'custom') return { date_from: S.dash.from, date_to: S.dash.to };
  if (['7', '30', '90'].includes(r)) { const d = new Date(); d.setDate(d.getDate() - Number(r)); return { date_from: localInput(d).slice(0, 10), date_to: localInput(today).slice(0, 10) }; }
  return { date_from: '', date_to: '' };
}
const STAT_FILTERS = {
  total: {}, open: { status: ['Open'] }, in_progress: { status: ['In Progress'] }, resolved: { status: ['Resolved', 'Closed'] },
  critical: { severity: ['Critical'] }, high: { severity: ['High'] }, under_review: { status: ['Under Review'] },
};
ACT['dash-stat'] = t => { resetFilters(); Object.assign(S.filters, STAT_FILTERS[t.dataset.k], dashDates()); go('#/tickets'); };

async function viewDashboard() {
  const d = await api('/dashboard?' + qs({ range: S.dash.range, from: S.dash.from, to: S.dash.to }));
  const c = d.cards;
  const stat = (k, label, ic, color) => html`<button class="stat" style="--c:${color}" data-act="dash-stat" data-k="${k}"><span class="chip">${icon(ic, 20)}</span><b>${c[k]}</b><small>${label}</small></button>`;
  const sev = S.meta.severities.map(s => ({ label: s, value: d.severity[s] || 0, color: SEV_COLOR[s] }));
  const sts = S.meta.statuses.map(s => ({ label: s, value: d.status[s] || 0, color: ST_COLOR[s] }));
  const recent = (title, list, ic) => html`<div class="card"><h3>${icon(ic, 18)} ${title}</h3>${list.length ? list.map(t => html`
    <a class="check" href="#/ticket/${t.id}" style="color:inherit"><div style="flex:1;min-width:0"><b>${t.incident_id}</b> ${sevPill(t.severity)}
    <div class="small muted clip" style="max-width:100%">${t.alert_title || t.description}</div></div><span class="small muted">${fmt(title === 'Recently created' ? t.created_at : t.updated_at)}</span></a>`) : html`<div class="empty small">Nothing here yet</div>`}</div>`;
  const R = S.dash.range;
  view(html`
  <div class="row between"><div><h1>Dashboard</h1><p class="sub">Your investigations at a glance.</p></div>
    <div class="row">
      <button class="btn primary" data-act="nav" data-to="#/new">${icon('plus', 18)} New ticket</button>
      <button class="btn" data-act="focus-search">${icon('search', 18)} Search tickets</button>
      <button class="btn" data-act="nav" data-to="#/reports">${icon('up', 18)} Import Excel</button>
      <button class="btn" data-act="nav" data-to="#/reports">${icon('down', 18)} Export data</button></div></div>
  <div class="card flat row" style="margin-bottom:22px;padding:14px 18px"><b>Show</b>
    <select data-change="dash-range" style="width:auto">${[['all', 'All time'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days'], ['custom', 'Custom range']].map(([v, l]) => html`<option value="${v}" ${v === R ? raw('selected') : ''}>${l}</option>`)}</select>
    ${R === 'custom' ? html`<input type="date" style="width:auto" value="${S.dash.from}" data-change="dash-from"><span>to</span><input type="date" style="width:auto" value="${S.dash.to}" data-change="dash-to">` : ''}
    <span class="muted small">Based on the incident date of each ticket.</span></div>
  <div class="stats">
    ${stat('total', 'Total tickets', 'list', '#8b7cf6')}${stat('open', 'Open', 'alert', '#ff7a8a')}${stat('in_progress', 'In progress', 'prog', '#4aa8ff')}
    ${stat('resolved', 'Resolved / closed', 'check', '#3fc597')}${stat('critical', 'Critical severity', 'flame', '#ff5f5f')}
    ${stat('high', 'High severity', 'alert', '#ff9a4d')}${stat('under_review', 'Awaiting review', 'eye', '#a58bff')}</div>
  <div class="grid g2" style="margin-bottom:20px">
    <div class="card"><h2>Tickets by severity</h2>${c.total ? donut(sev, c.total) : html`<div class="empty">No data yet</div>`}</div>
    <div class="card"><h2>Tickets by status</h2>${c.total ? donut(sts, c.total) : html`<div class="empty">No data yet</div>`}</div>
    <div class="card"><h2>Tickets by alert source</h2>${d.sources.length ? hbars(d.sources) : html`<div class="empty">No data yet</div>`}</div>
    <div class="card"><h2>Incident trend <span class="muted small">per ${d.trend_unit}</span></h2>${lineChart(d.trend)}</div>
    <div class="card" style="grid-column:1/-1"><h2>Monthly investigation activity <span class="muted small">last 12 months</span></h2>${groupedBars(d.monthly)}</div></div>
  <h2>Recent activity</h2>
  <div class="grid g3">${recent('Recently created', d.recent.created, 'plus')}${recent('Recently updated', d.recent.updated, 'edit')}${recent('Recently resolved', d.recent.resolved, 'check')}</div>`);
}
ACT.nav = t => go(t.dataset.to);
ACT['focus-search'] = () => { const i = $('#gsearch'); i && i.focus(); };
CHG['dash-range'] = t => { S.dash.range = t.value; if (t.value !== 'custom') route(); else route(); };
CHG['dash-from'] = t => { S.dash.from = t.value; route(); };
CHG['dash-to'] = t => { S.dash.to = t.value; route(); };

/* =============================== TICKETS LIST =============================== */
function resetFilters() { S.filters = { q: '', severity: [], status: [], source: [], investigator: [], category: [], user: [], location: [], tags: [], date_from: '', date_to: '', sort: 'newest', page: 1 }; }
const SORTS = [['newest', 'Newest first'], ['oldest', 'Oldest first'], ['severity', 'Highest severity'], ['updated', 'Recently updated'], ['incident_id', 'Incident ID']];

async function viewTickets() {
  await loadFacets();
  const f = S.filters, fa = S.facets;
  const sel = (key, label, list) => html`<label class="f">${label}<select data-change="tk-filter" data-key="${key}">${optList(list, (f[key] || [])[0], 'All')}</select></label>`;
  const chips = (key, list) => html`<div class="chips">${list.map(v => html`<button class="chipbtn ${f[key].includes(v) ? 'on' : ''}" data-act="tk-chip" data-key="${key}" data-v="${v}">${v}</button>`)}</div>`;
  view(html`
  <div class="row between"><div><h1>All tickets</h1><p class="sub">Search across every field, then narrow down with filters.</p></div>
    <button class="btn primary" data-act="nav" data-to="#/new">${icon('plus', 18)} New ticket</button></div>
  <div class="card" style="margin-bottom:20px">
    <div class="row"><div style="position:relative;flex:1;min-width:240px"><span style="position:absolute;left:15px;top:11px;color:var(--muted)">${icon('search', 18)}</span>
      <input id="tk-q" style="padding-left:44px" type="search" placeholder="Search anything: HP, an IP address, a hostname, a command, a hash…" value="${f.q}" data-input="tk-q"></div>
      <select data-change="tk-filter" data-key="sort" style="width:auto">${SORTS.map(([v, l]) => html`<option value="${v}" ${v === f.sort ? raw('selected') : ''}>${l}</option>`)}</select>
      <button class="btn" data-act="tk-toggle">${icon('filter', 18)} Filters</button>
      <button class="btn" data-act="tk-clear">${icon('x', 16)} Clear</button></div>
    <div id="tk-filters" class="${S.showFilters ? '' : 'hidden'}" style="margin-top:18px">
      <div class="grid" style="gap:14px">
        <div><div class="small muted" style="font-weight:800;margin-bottom:6px">Severity</div>${chips('severity', S.meta.severities)}</div>
        <div><div class="small muted" style="font-weight:800;margin-bottom:6px">Status</div>${chips('status', S.meta.statuses)}</div>
        <div class="fgrid">${sel('source', 'Alert source', fa.sources)}${sel('investigator', 'Investigator', fa.investigators)}${sel('category', 'Incident category', fa.categories)}
          ${sel('user', 'User', fa.users)}${sel('location', 'Location', fa.locations)}${sel('tags', 'Tag', fa.tags)}
          <label class="f">From date<input type="date" data-change="tk-filter" data-key="date_from" value="${f.date_from}"></label>
          <label class="f">To date<input type="date" data-change="tk-filter" data-key="date_to" value="${f.date_to}"></label></div></div></div></div>
  <div class="card"><div id="tk-results"><div class="empty">Loading…</div></div></div>`);
  loadTickets();
}
ACT['tk-toggle'] = () => { S.showFilters = !S.showFilters; $('#tk-filters').classList.toggle('hidden', !S.showFilters); };
ACT['tk-clear'] = () => { resetFilters(); viewTickets(); };
ACT['tk-chip'] = t => {
  const arr = S.filters[t.dataset.key], v = t.dataset.v, i = arr.indexOf(v);
  i >= 0 ? arr.splice(i, 1) : arr.push(v);
  t.classList.toggle('on'); S.filters.page = 1; loadTickets();
};
CHG['tk-filter'] = t => {
  const k = t.dataset.key;
  S.filters[k] = Array.isArray(S.filters[k]) ? (t.value ? [t.value] : []) : t.value;
  S.filters.page = 1; loadTickets();
};
const searchDebounced = debounce(() => loadTickets(), 250);
INP['tk-q'] = t => { S.filters.q = t.value; S.filters.page = 1; searchDebounced(); };
ACT['tk-page'] = t => { S.filters.page = Number(t.dataset.p); loadTickets(); };
ACT['open-ticket'] = t => go('#/ticket/' + t.dataset.id);

async function loadTickets() {
  const box = $('#tk-results'); if (!box) return;
  const r = await api('/tickets?' + qs({ ...S.filters, page_size: 25 })).catch(e => { fail(e); return null; });
  if (!r || !$('#tk-results')) return;
  const from = r.total ? (r.page - 1) * r.page_size + 1 : 0, to = Math.min(r.total, r.page * r.page_size);
  box.innerHTML = val(r.total === 0 ? html`<div class="empty">${S.filters.q || S.filters.severity.length || S.filters.status.length ? 'No tickets match your search and filters.' : 'No tickets yet. Create your first one with “New ticket”.'}</div>` : html`
    <div class="tbl-wrap"><table><thead><tr><th>S.No.</th><th>Incident ID</th><th>Date &amp; time</th><th>Alert</th><th>Source</th><th>Severity</th><th>Status</th><th>Investigator</th><th>Updated</th></tr></thead><tbody>
    ${r.items.map(t => html`<tr class="click" data-act="open-ticket" data-id="${t.id}"><td class="muted">${t.id}</td><td><b>${t.incident_id}</b></td><td class="small">${fmt(t.incident_datetime)}</td>
      <td class="clip"><div>${t.alert_title || t.description}</div>${t.tags ? html`<div>${tagList(t.tags)}</div>` : ''}</td><td>${t.alert_source}</td><td>${sevPill(t.severity)}</td><td>${stPill(t.status)}</td>
      <td>${t.primary_investigator || '—'}</td><td class="small muted">${fmt(t.updated_at)}</td></tr>`)}</tbody></table></div>
    <div class="pager"><button class="btn sm" data-act="tk-page" data-p="${r.page - 1}" ${r.page <= 1 ? raw('disabled') : ''}>Previous</button>
      <span class="muted small">${from}–${to} of ${r.total} · page ${r.page} of ${r.pages}</span>
      <button class="btn sm" data-act="tk-page" data-p="${r.page + 1}" ${r.page >= r.pages ? raw('disabled') : ''}>Next</button></div>`);
}

/* =============================== TICKET FORM =============================== */
const SECTIONS = [
  ['Incident information', ['incident_id', 'incident_datetime', 'alert_source', 'alert_title', 'severity', 'status', 'description', 'user_name', 'location', 'ip_address']],
  ['Asset & technical', ['hostname', 'asset_name', 'operating_system', 'mac_address', 'category', 'detection_rule', 'file_name', 'file_path', 'process_name', 'commands', 'hashes']],
  ['Investigation', ['primary_investigator', 'location_investigator', 'investigation_notes', 'root_cause']],
  ['Remediation & outcome', ['remediation', 'final_verdict', 'recommendations']],
  ['Tags & checklist', ['tags', '_checklist']],
];
const FIELD_UI = {
  incident_id: { req: 1, ph: 'e.g. INC-001' }, incident_datetime: { type: 'datetime-local', req: 1 }, alert_source: { req: 1, list: 'sources', ph: 'e.g. Defender, SIEM, Firewall' },
  alert_title: { ph: 'Short descriptive name', wide: 1 }, severity: { req: 1, select: 'severity' }, status: { select: 'status' }, description: { req: 1, ta: 1, wide: 1 },
  user_name: { list: 'users' }, location: { list: 'locations' }, ip_address: { ph: 'e.g. 10.0.0.5', code: 1 }, hostname: { code: 1 }, asset_name: {}, operating_system: { list: 'operating_systems', ph: 'Windows, Linux…' },
  mac_address: { code: 1 }, category: { list: 'categories', ph: 'Malware, Phishing, Suspicious Login…' }, detection_rule: {}, file_name: {}, file_path: { code: 1 }, process_name: {},
  commands: { ta: 1, wide: 1, code: 1, ph: 'Documentation only — never executed by IncidentHub' }, hashes: { ta: 1, wide: 1, code: 1, ph: 'SHA256 / MD5, one per line' },
  primary_investigator: { list: 'investigators' }, location_investigator: { list: 'investigators' }, investigation_notes: { ta: 1, wide: 1, tall: 1 }, root_cause: { ta: 1, wide: 1 },
  remediation: { ta: 1, wide: 1 }, final_verdict: { ta: 1, wide: 1 }, recommendations: { ta: 1, wide: 1 }, tags: { wide: 1, ph: 'Comma separated, e.g. hp, laptop, malware' },
};
function fieldHtml(key, T, errs) {
  const u = FIELD_UI[key] || {}, label = S.meta.labelMap[key], v = T[key] ?? '';
  let inp;
  if (u.select === 'severity') inp = html`<select name="${key}">${optList(S.meta.severities, v || 'Medium')}</select>`;
  else if (u.select === 'status') inp = html`<select name="${key}">${optList(S.meta.statuses, v || 'Open')}</select>`;
  else if (u.ta) inp = html`<textarea name="${key}" class="${u.code ? 'code' : ''}" placeholder="${u.ph || ''}" style="${u.tall ? 'min-height:200px' : ''}">${v}</textarea>`;
  else inp = html`<input name="${key}" type="${u.type || 'text'}" class="${u.code ? 'code' : ''}" value="${v}" placeholder="${u.ph || ''}" ${u.list ? raw(`list="dl-${u.list}"`) : ''} autocomplete="off">`;
  return html`<label class="f ${u.wide ? 'wide' : ''} ${errs[key] ? 'err' : ''}" data-f="${key}">${label}${u.req ? html` <span class="req">*</span>` : ''}${inp}${errs[key] ? html`<span class="err-msg">${errs[key]}</span>` : ''}</label>`;
}
async function viewForm(id, params = new URLSearchParams()) {
  await loadFacets();
  const [templates, existing] = await Promise.all([api('/templates'), id ? api('/tickets/' + id) : null]);
  let T = existing || { incident_datetime: localInput(), severity: 'Medium', status: 'Open' };
  if (existing) T = { ...existing, incident_datetime: (existing.incident_datetime || '').slice(0, 16) };
  let noteId = null;
  if (!id && params.get('note')) {
    const n = (await api('/notes')).find(x => String(x.id) === params.get('note'));
    if (n) { noteId = n.id; T = { ...T, alert_title: n.title, description: n.body || n.title, investigation_notes: n.body }; }
  }
  S.tplCache = templates;
  const dl = (id_, list) => html`<datalist id="dl-${id_}">${list.map(o => html`<option value="${o}"></option>`)}</datalist>`;
  view(html`
  <div class="row between"><div><h1>${id ? 'Edit ticket ' + existing.incident_id : 'New ticket'}</h1><p class="sub">Only the fields marked * are required. Everything else can stay empty.</p></div>
    ${!id ? html`<label class="f" style="min-width:240px">Start from a template<select data-change="tpl-apply"><option value="">Blank ticket</option>${templates.map(t => html`<option value="${t.id}">${t.name}</option>`)}</select></label>` : ''}</div>
  ${noteId ? html`<div class="warn" style="margin-bottom:16px">Creating a ticket from your quick note. The note will be linked once you save.</div>` : ''}
  <form id="tform" data-id="${id || ''}" data-note="${noteId || ''}" novalidate>
    <div class="tabs" role="tablist">${SECTIONS.map(([n], i) => html`<button type="button" class="tab ${i === 0 ? 'on' : ''}" data-act="form-tab" data-i="${i}" role="tab">${n}</button>`)}</div>
    ${SECTIONS.map(([n, keys], i) => html`<div class="card sec ${i === 0 ? 'on' : ''}" data-sec="${i}"><h2>${n}</h2><div class="fgrid">
      ${keys.map(k => k === '_checklist' ? (id ? html`<div class="wide muted small">Manage the remediation checklist from the ticket’s Remediation tab.</div>` : html`<label class="f wide">Remediation checklist <span class="small">(one task per line)</span><textarea name="_checklist" id="f-checklist" placeholder="Isolate host&#10;Reset password">${T._checklist || ''}</textarea></label>`) : fieldHtml(k, T, {}))}</div>
      <div class="row" style="justify-content:space-between;margin-top:20px"><button type="button" class="btn" data-act="form-nav" data-d="-1" ${i === 0 ? raw('disabled') : ''}>Back</button>
      <button type="button" class="btn" data-act="form-nav" data-d="1" ${i === SECTIONS.length - 1 ? raw('disabled') : ''}>Next section</button></div></div>`)}
    <div class="savebar"><button type="button" class="btn" data-act="nav" data-to="${id ? '#/ticket/' + id : '#/tickets'}">Cancel</button><button type="button" class="btn primary" data-act="form-save">${icon('check', 18)} ${id ? 'Save changes' : 'Create ticket'}</button></div></form>
  ${dl('sources', S.facets.sources)}${dl('users', S.facets.users)}${dl('locations', S.facets.locations)}${dl('categories', [...new Set([...S.facets.categories, 'Malware', 'Phishing', 'Suspicious Login', 'Endpoint Alert', 'VAPT Finding'])])}
  ${dl('investigators', S.facets.investigators)}${dl('operating_systems', [...new Set([...S.facets.operating_systems || [], 'Windows', 'Linux', 'macOS', 'Android', 'iOS'])])}`);
}
function showSec(i) {
  $$('.sec').forEach(s => s.classList.toggle('on', s.dataset.sec === String(i)));
  $$('#tform .tab').forEach((t, n) => t.classList.toggle('on', n === Number(i)));
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
ACT['form-tab'] = t => showSec(t.dataset.i);
ACT['form-nav'] = t => { const cur = $$('#tform .tab').findIndex(x => x.classList.contains('on')); showSec(cur + Number(t.dataset.d)); };
CHG['tpl-apply'] = t => {
  const tpl = (S.tplCache || []).find(x => String(x.id) === t.value); if (!tpl) return;
  const set = (n, v) => { const el = $(`#tform [name="${n}"]`); if (el && v) el.value = v; };
  set('category', tpl.category); set('severity', tpl.severity); set('tags', tpl.tags);
  set('investigation_notes', tpl.investigation_notes); set('recommendations', tpl.recommendations);
  const cl = $('#f-checklist'); if (cl) cl.value = (tpl.checklist || []).join('\n');
  toast(`Template “${tpl.name}” applied. Incident details are left for you to fill in.`);
};
ACT['form-save'] = async t => {
  const form = $('#tform'), id = form.dataset.id;
  const data = Object.fromEntries(new FormData(form).entries());
  const checklist = (data._checklist || '').split('\n').map(s => s.trim()).filter(Boolean); delete data._checklist;
  $$('.err', form).forEach(l => { l.classList.remove('err'); const m = $('.err-msg', l); m && m.remove(); });
  t.disabled = true;
  try {
    let tid = id;
    if (id) await api('/tickets/' + id, { method: 'PUT', body: data });
    else {
      tid = (await api('/tickets', { method: 'POST', body: { ...data, checklist } })).id;
      if (form.dataset.note) await api(`/notes/${form.dataset.note}/link`, { method: 'POST', body: { ticket_id: tid } });
    }
    toast(id ? 'Ticket saved' : 'Ticket created');
    go('#/ticket/' + tid);
  } catch (e) {
    const keys = Object.keys(e.errors || {});
    keys.forEach(k => {
      const l = $(`#tform [data-f="${k}"]`); if (!l) return;
      l.classList.add('err'); l.insertAdjacentHTML('beforeend', `<span class="err-msg">${esc(e.errors[k])}</span>`);
    });
    if (keys.length) { const first = $(`#tform [data-f="${keys[0]}"]`); if (first) { showSec(first.closest('.sec').dataset.sec); first.scrollIntoView({ block: 'center' }); } }
    fail(e);
  } finally { t.disabled = false; }
};

/* =============================== TICKET DETAIL =============================== */
const ACTIONS = {
  created: 'Ticket created', updated: 'Ticket updated', status_changed: 'Status changed', severity_changed: 'Severity changed',
  remediation_updated: 'Remediation updated', verdict_updated: 'Final verdict updated', note_added: 'Investigation note added',
  artifact_uploaded: 'Artifact uploaded', artifact_deleted: 'Artifact deleted', artifact_updated: 'Artifact details edited',
  checklist_added: 'Checklist task added', checklist_done: 'Checklist task completed', checklist_reopened: 'Checklist task reopened',
  checklist_removed: 'Checklist task removed', related_linked: 'Related ticket linked', related_unlinked: 'Related ticket unlinked',
  deleted: 'Ticket deleted', imported: 'Imported from Excel',
};
function actionLabel(a) { return a.startsWith('import_') ? (ACTIONS[a.slice(7)] || a) + ' (Excel import)' : (ACTIONS[a] || a); }
function actionDetail(d) {
  const out = [];
  if (d.from !== undefined) out.push(html`<div>${d.from || '(empty)'} → <b>${d.to || '(empty)'}</b></div>`);
  if (d.fields) Object.entries(d.fields).forEach(([k, [o, n]]) => out.push(html`<div><b>${k}:</b> <span class="muted">${o || '(empty)'}</span> → ${n || '(empty)'}</div>`));
  if (d.note) out.push(html`<div class="prose">${d.note}</div>`);
  if (d.file) out.push(html`<div class="mono">${d.file}${d.size ? ' · ' + bytes(d.size) : ''}</div>`);
  if (d.with) out.push(html`<div>with <b>${d.with}</b></div>`);
  if (d.task) out.push(html`<div>${d.task}</div>`);
  if (d.severity && d.status && !d.from) out.push(html`<div class="small muted">${d.severity} · ${d.status}</div>`);
  return out;
}
const kv = (label, v, { wide, mono } = {}) => html`<div class="${wide ? 'wide' : ''}"><dt>${label}</dt><dd class="${mono ? 'mono' : ''}">${v || html`<span class="muted">—</span>`}</dd></div>`;

async function viewTicket(id, tab = 'overview') {
  await loadFacets();
  const t = await api('/tickets/' + id);
  const tabs = [['overview', 'Overview'], ['investigation', 'Investigation'], ['remediation', 'Remediation'], ['artifacts', 'Artifacts'], ['activity', 'Activity history']];
  let body;
  if (tab === 'overview') {
    body = html`<div class="card"><h2>Details</h2><dl class="kv">
      ${kv('Incident ID', t.incident_id)}${kv('Date & time', fmt(t.incident_datetime))}${kv('Alert source', t.alert_source)}${kv('Severity', sevPill(t.severity))}${kv('Status', stPill(t.status))}${kv('Category', t.category)}
      ${kv('User', t.user_name)}${kv('Location', t.location)}${kv('IP address', t.ip_address, { mono: 1 })}${kv('Hostname', t.hostname, { mono: 1 })}${kv('Asset', t.asset_name)}${kv('Operating system', t.operating_system)}
      ${kv('MAC address', t.mac_address, { mono: 1 })}${kv('Detection rule', t.detection_rule)}${kv('Primary investigator', t.primary_investigator)}${kv('Location-based investigator', t.location_investigator)}
      ${kv('Tags', t.tags ? tagList(t.tags) : '', { wide: 1 })}${kv('Description', t.description, { wide: 1 })}${kv('Final verdict', t.final_verdict, { wide: 1 })}
      ${kv('Created', fmt(t.created_at))}${kv('Last updated', fmt(t.updated_at))}</dl></div>
    <div class="card" style="margin-top:20px"><h2>Related tickets</h2>
      ${t.related.length ? t.related.map(r => html`<div class="check"><a href="#/ticket/${r.id}" style="flex:1;color:inherit"><b>${r.incident_id}</b> ${sevPill(r.severity)} ${stPill(r.status)} <span class="muted small">${r.alert_title}</span></a><button class="btn sm icon" title="Unlink" data-act="unrelate" data-id="${r.id}">${icon('x', 14)}</button></div>`) : html`<p class="muted">No linked tickets. Link alerts from the same host, user or campaign.</p>`}
      <div class="row" style="margin-top:12px"><input id="rel-in" list="dl-rel" placeholder="Incident ID to link" style="max-width:260px"><datalist id="dl-rel">${S.facets.incidents.filter(i => i.id !== t.id).map(i => html`<option value="${i.incident_id}"></option>`)}</datalist>
      <button class="btn sm" data-act="relate">${icon('link', 16)} Link ticket</button></div></div>`;
  } else if (tab === 'investigation') {
    body = html`<div class="card"><div class="row between"><h2>Investigation notes</h2><button class="btn sm primary" data-act="add-note">${icon('plus', 16)} Add investigation note</button></div>
      ${t.investigation_notes ? html`<pre class="block">${t.investigation_notes}</pre>` : html`<p class="muted">No notes yet.</p>`}</div>
    <div class="grid g2" style="margin-top:20px"><div class="card"><h3>Command(s) executed</h3>${t.commands ? html`<pre class="block">${t.commands}</pre>` : html`<p class="muted">—</p>`}<p class="small muted">Saved for documentation only; IncidentHub never runs them.</p></div>
      <div class="card"><h3>Hashes</h3>${t.hashes ? html`<pre class="block">${t.hashes}</pre>` : html`<p class="muted">—</p>`}</div></div>
    <div class="card" style="margin-top:20px"><dl class="kv">${kv('File name', t.file_name, { mono: 1 })}${kv('File path', t.file_path, { mono: 1 })}${kv('Process name', t.process_name, { mono: 1 })}${kv('Root cause', t.root_cause, { wide: 1 })}</dl></div>`;
  } else if (tab === 'remediation') {
    const done = t.checklist.filter(c => c.done).length;
    body = html`<div class="grid g2"><div class="card"><h2>Remediation</h2><div class="prose">${t.remediation || html`<span class="muted">Nothing recorded yet.</span>`}</div>
        <h3 style="margin-top:20px">Final verdict</h3><div class="prose">${t.final_verdict || html`<span class="muted">—</span>`}</div>
        <h3 style="margin-top:20px">Recommendations</h3><div class="prose">${t.recommendations || html`<span class="muted">—</span>`}</div></div>
      <div class="card"><h2>Checklist ${t.checklist.length ? html`<span class="muted small">${done}/${t.checklist.length} done</span>` : ''}</h2>
        ${t.checklist.map(c => html`<div class="check ${c.done ? 'done' : ''}"><input type="checkbox" ${c.done ? raw('checked') : ''} data-change="chk" data-id="${c.id}"><span>${c.text}</span><button class="btn sm icon" title="Remove" data-act="chk-del" data-id="${c.id}">${icon('x', 14)}</button></div>`)}
        <div class="row" style="margin-top:12px"><input id="chk-in" placeholder="Add a remediation task" style="flex:1"><button class="btn sm primary" data-act="chk-add">${icon('plus', 16)} Add</button></div></div></div>`;
  } else if (tab === 'artifacts') {
    body = html`<div class="card" style="margin-bottom:20px"><h2>Add artifacts</h2>${uploadPanel(t.incident_id)}</div><div id="art-box"><div class="empty">Loading…</div></div>`;
  } else {
    const acts = await api(`/tickets/${id}/activity`);
    body = html`<div class="card"><h2>Activity history</h2><p class="muted small">A read-only audit trail. Entries cannot be edited or deleted from the app.</p><div class="tl" style="margin-top:16px">
      ${acts.map(a => html`<div class="tl-item"><div class="row between"><b>${actionLabel(a.action)}</b><span class="small muted">${fmt(a.ts)}</span></div>${actionDetail(a.details)}</div>`)}</div></div>`;
  }
  view(html`
  <div class="row between"><div><div class="muted small"><a href="#/tickets">All tickets</a> / ${t.incident_id}</div>
    <h1>${t.alert_title || t.description.slice(0, 80)}</h1><div class="row">${sevPill(t.severity)}${stPill(t.status)}<span class="muted small">${t.incident_id} · ${fmt(t.incident_datetime)}</span></div></div>
    <div class="row"><select data-change="set-status" data-id="${t.id}" style="width:auto" title="Change status">${optList(S.meta.statuses, t.status)}</select>
      <button class="btn" data-act="nav" data-to="#/edit/${t.id}">${icon('edit', 16)} Edit ticket</button>
      <button class="btn" data-act="nav" data-to="#/ticket/${t.id}/artifacts">${icon('clip', 16)} Add artifact</button>
      <button class="btn coral" data-act="del-ticket" data-id="${t.id}" data-iid="${t.incident_id}">${icon('trash', 16)} Delete</button></div></div>
  <div class="tabs">${tabs.map(([k, l]) => html`<button class="tab ${k === tab ? 'on' : ''}" data-act="nav" data-to="#/ticket/${t.id}/${k}">${l}${k === 'artifacts' && t.artifact_count ? html`<span class="badge">${t.artifact_count}</span>` : ''}${k === 'remediation' && t.checklist.length ? html`<span class="badge">${t.checklist.filter(c => c.done).length}/${t.checklist.length}</span>` : ''}</button>`)}</div>
  ${body}`);
  S.cur = t;
  if (tab === 'artifacts') loadArtifacts({ ticket_id: t.id }, '#art-box', true);
}
CHG['set-status'] = async t => { await api('/tickets/' + t.dataset.id, { method: 'PUT', body: { status: t.value } }); toast('Status updated'); route(); };
ACT['del-ticket'] = async t => {
  if (!await confirmBox('Delete this ticket?', `Ticket ${t.dataset.iid} and its checklist will be removed. Its artifact files are moved to the “_trash” folder, not destroyed, and the audit entry is kept. A backup is the only way to fully restore it.`, 'Delete ticket', true)) return;
  await api('/tickets/' + t.dataset.id, { method: 'DELETE' }); toast('Ticket deleted'); go('#/tickets');
};
ACT['add-note'] = () => modal(html`<h2>Add investigation note</h2><label class="f">Note (timestamped automatically)<textarea id="note-in" style="min-height:140px"></textarea></label>
  <div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" data-act="overlay-close">Cancel</button><button class="btn primary" data-act="note-save">Save note</button></div>`);
ACT['note-save'] = async () => { await api(`/tickets/${S.cur.id}/notes`, { method: 'POST', body: { text: $('#note-in').value } }); closeModal(); toast('Note added'); route(); };
ACT.relate = async () => { await api(`/tickets/${S.cur.id}/related`, { method: 'POST', body: { incident_id: $('#rel-in').value } }); toast('Tickets linked'); route(); };
ACT.unrelate = async t => { await api(`/tickets/${S.cur.id}/related/${t.dataset.id}`, { method: 'DELETE' }); route(); };
ACT['chk-add'] = async () => { const v = $('#chk-in').value.trim(); if (!v) return; await api(`/tickets/${S.cur.id}/checklist`, { method: 'POST', body: { text: v } }); route(); };
ACT['chk-del'] = async t => { await api('/checklist/' + t.dataset.id, { method: 'DELETE' }); route(); };
CHG.chk = async t => { await api('/checklist/' + t.dataset.id, { method: 'PATCH', body: { done: t.checked } }); route(); };
