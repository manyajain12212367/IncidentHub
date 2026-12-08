'use strict';
/* ---------- tiny templating with automatic HTML escaping (XSS-safe by default) ---------- */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
class Raw { constructor(s) { this.s = s; } }
const raw = s => new Raw(s);
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ESC[c]);
const val = v => v instanceof Raw ? v.s : (v === false || v == null) ? '' : Array.isArray(v) ? v.map(val).join('') : esc(v);
const html = (s, ...v) => new Raw(s.reduce((a, x, i) => a + x + (i < v.length ? val(v[i]) : ''), ''));
const slug = s => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-');

const ICONS = {
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/><path d="m9 12 2 2 4-4"/>',
  dash: '<rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  clip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
  sheet: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/>',
  sliders: '<path d="M4 6h8M18 6h2M4 12h2M12 12h8M4 18h10M20 18h0"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  left: '<path d="m11 17-5-5 5-5M18 17l-5-5 5-5"/>',
  down: '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>',
  up: '<path d="M12 15V3M7 8l5-5 5 5M5 21h14"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v6M14 11v6"/>',
  edit: '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
  note: '<path d="M5 3h10l4 4v14H5z"/><path d="M9 12h6M9 16h4"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  img: '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-8 8"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/>',
  filter: '<path d="M3 5h18l-7 8v6l-4-2v-4z"/>',
  alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h0"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  flame: '<path d="M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3-1-6 1-9z"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  prog: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5h5"/>',
  zin: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M8 11h6M11 8v6"/>',
  zout: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M8 11h6"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  box: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
  restore: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
};
const icon = (n, size = 20) => raw(`<svg class="ic" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ''}</svg>`);

/* ---------- state ---------- */
const S = {
  meta: { severities: ['Critical', 'High', 'Medium', 'Low', 'Informational'], statuses: ['Open', 'In Progress', 'Under Review', 'Resolved', 'Closed'] },
  facets: { sources: [], investigators: [], categories: [], users: [], locations: [], tags: [], incidents: [] },
  settings: {}, auth: { pin_enabled: false }, lastActive: Date.now(),
  filters: { q: '', severity: [], status: [], source: [], investigator: [], category: [], user: [], location: [], tags: [], date_from: '', date_to: '', sort: 'newest', page: 1 },
  dash: { range: 'all', from: '', to: '' },
};

/* ---------- formatting ---------- */
const pad = n => String(n).padStart(2, '0');
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function fmt(iso, withTime = true) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d)) return String(iso);
  return `${pad(d.getDate())} ${MON[d.getMonth()]} ${d.getFullYear()}` + (withTime ? `, ${pad(d.getHours())}:${pad(d.getMinutes())}` : '');
}
const localInput = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
function bytes(n) {
  n = Number(n) || 0;
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n < 10 && i ? n.toFixed(1) : Math.round(n)} ${u[i]}`;
}
const sevPill = s => html`<span class="pill sev-${slug(s)}"><i></i>${s}</span>`;
const stPill = s => html`<span class="pill st-${slug(s)}"><i></i>${s}</span>`;
const tagList = t => html`${(t || '').split(',').filter(Boolean).map(x => html`<span class="tag">${x}</span>`)}`;
const optList = (list, sel, blank) => html`${blank != null ? html`<option value="">${blank}</option>` : ''}${list.map(o => html`<option value="${o}" ${o === sel ? raw('selected') : ''}>${o}</option>`)}`;
const SEV_COLOR = { Critical: '#ff6b6b', High: '#ff9a4d', Medium: '#e8b52e', Low: '#3fc597', Informational: '#4aa8ff' };
const ST_COLOR = { Open: '#ff7a8a', 'In Progress': '#4aa8ff', 'Under Review': '#a58bff', Resolved: '#3fc597', Closed: '#9a96b8' };
const PALETTE = ['#8b7cf6', '#62b4ff', '#5fcfa6', '#ffb27c', '#ff8b7e', '#f5c64f', '#b9acff', '#7fd4e6'];

/* ---------- api ---------- */
class ApiErr extends Error { constructor(msg, errors = {}, status = 0) { super(msg); this.errors = errors; this.status = status; } }
async function api(path, { method = 'GET', body, form } = {}) {
  const opts = { method, headers: { 'X-Requested-With': 'IncidentHub' }, credentials: 'same-origin' };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  if (form) opts.body = form;
  let r;
  try { r = await fetch('/api' + path, opts); } catch { throw new ApiErr('Cannot reach the IncidentHub server. Is it still running?'); }
  if (r.status === 401) { showLock(); throw new ApiErr('Locked', {}, 401); }
  let data = null;
  try { data = await r.json(); } catch { /* not json */ }
  if (!r.ok) {
    const d = data && (data.message || data.detail);
    throw new ApiErr(typeof d === 'string' ? d : d ? JSON.stringify(d) : `Request failed (${r.status})`, (data && data.errors) || {}, r.status);
  }
  return data;
}
const qs = obj => {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(obj)) {
    if (Array.isArray(v)) v.filter(Boolean).forEach(x => u.append(k, x));
    else if (v !== '' && v != null) u.set(k, v);
  }
  return u.toString();
};

/* ---------- toasts / modal ---------- */
function toast(msg, kind = 'good') {
  const t = document.createElement('div');
  t.className = 'toast ' + kind;
  t.append(msg);
  $('#toasts').append(t);
  setTimeout(() => t.remove(), kind === 'bad' ? 6000 : 3200);
}
const fail = e => { if (e.status !== 401) toast(e.message || 'Something went wrong', 'bad'); };

function modal(content, { wide = false } = {}) {
  const o = $('#overlay');
  o.innerHTML = val(html`<div class="overlay" data-act="overlay-close"><div class="card modal" style="${wide ? 'width:min(820px,100%)' : ''}" role="dialog" aria-modal="true">${content}</div></div>`);
  const f = $('input,textarea,select,button.primary', o);
  if (f) f.focus();
}
const closeModal = () => { $('#overlay').innerHTML = ''; };
function confirmBox(title, text, ok = 'Confirm', danger = false) {
  return new Promise(res => {
    modal(html`<h2>${title}</h2><p class="prose">${text}</p><div class="row" style="justify-content:flex-end;margin-top:18px">
      <button class="btn" data-act="cb-no">Cancel</button><button class="btn ${danger ? 'coral' : 'primary'}" data-act="cb-yes">${ok}</button></div>`);
    window.__cb = res;
  });
}

/* ---------- charts (plain SVG/CSS; no external libraries so everything works offline) ---------- */
function donut(items, total) {
  const R = 52, C = 2 * Math.PI * R;
  let off = 0;
  const arcs = items.filter(i => i.value > 0).map(i => {
    const len = (i.value / total) * C;
    const a = html`<circle class="pt" cx="70" cy="70" r="${R}" fill="none" stroke="${i.color}" stroke-width="20" stroke-dasharray="${len} ${C - len}" stroke-dashoffset="${-off}" transform="rotate(-90 70 70)"><title>${i.label}: ${i.value}</title></circle>`;
    off += len;
    return a;
  });
  return html`<div class="row" style="gap:24px;flex-wrap:nowrap">
    <svg class="chart" width="140" height="140" viewBox="0 0 140 140" role="img" aria-label="Donut chart">
      <circle cx="70" cy="70" r="${R}" fill="none" stroke="var(--input)" stroke-width="20"/>${arcs}
      <text x="70" y="68" text-anchor="middle" style="font-size:24px;font-weight:800;fill:var(--text)">${total}</text>
      <text x="70" y="86" text-anchor="middle">tickets</text></svg>
    <div class="legend">${items.map(i => html`<div><i style="background:${i.color}"></i>${i.label} <span class="muted">${i.value}</span></div>`)}</div></div>`;
}
function hbars(items) {
  const max = Math.max(1, ...items.map(i => i.value));
  return html`${items.map((i, n) => html`<div class="bar-row"><span class="lbl" title="${i.label}">${i.label}</span>
    <div class="bar-track"><div class="bar-fill" style="width:${(i.value / max) * 100}%;background:linear-gradient(90deg,${PALETTE[(n + 6) % 8]},${PALETTE[n % 8]})"></div></div><span>${i.value}</span></div>`)}`;
}
function lineChart(points) {
  const W = 620, H = 210, L = 34, B = 28, T = 12, Rr = 10;
  if (!points.length) return html`<div class="empty">No tickets in this period yet.</div>`;
  const max = Math.max(1, ...points.map(p => p.value));
  const x = i => L + (points.length === 1 ? (W - L - Rr) / 2 : i * (W - L - Rr) / (points.length - 1));
  const y = v => T + (H - T - B) * (1 - v / max);
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p.value).toFixed(1)}`).join(' ');
  const area = `${line} L${x(points.length - 1).toFixed(1)} ${H - B} L${x(0).toFixed(1)} ${H - B}Z`;
  const step = Math.ceil(points.length / 7);
  const ticks = [0, Math.ceil(max / 2), max];
  return html`<svg class="chart" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Trend">
    <defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8b7cf6" stop-opacity=".4"/><stop offset="1" stop-color="#8b7cf6" stop-opacity="0"/></linearGradient></defs>
    ${ticks.map(t => html`<line class="grid-l" x1="${L}" x2="${W - Rr}" y1="${y(t)}" y2="${y(t)}"/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${t}</text>`)}
    <path d="${area}" fill="url(#ga)"/><path d="${line}" fill="none" stroke="#8b7cf6" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
    ${points.map((p, i) => html`<circle class="pt" cx="${x(i)}" cy="${y(p.value)}" r="5" fill="#8b7cf6" stroke="var(--card)" stroke-width="2"><title>${p.label}: ${p.value}</title></circle>${i % step === 0 ? html`<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${p.label.length > 7 ? p.label.slice(5) : p.label}</text>` : ''}`)}</svg>`;
}
function groupedBars(rows) {
  const W = 620, H = 210, L = 34, B = 28, T = 12;
  const max = Math.max(1, ...rows.flatMap(r => [r.tickets, r.activity]));
  const bw = (W - L - 10) / rows.length;
  const y = v => T + (H - T - B) * (1 - v / max);
  return html`<svg class="chart" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Monthly activity">
    ${[0, Math.ceil(max / 2), max].map(t => html`<line class="grid-l" x1="${L}" x2="${W - 10}" y1="${y(t)}" y2="${y(t)}"/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${t}</text>`)}
    ${rows.map((r, i) => {
      const x0 = L + i * bw + bw * .12, w = bw * .36;
      return html`<rect class="bar" x="${x0}" y="${y(r.tickets)}" width="${w}" height="${H - B - y(r.tickets)}" rx="5" fill="#8b7cf6"><title>${r.month}: ${r.tickets} tickets</title></rect>
      <rect class="bar" x="${x0 + w + 2}" y="${y(r.activity)}" width="${w}" height="${H - B - y(r.activity)}" rx="5" fill="#5fcfa6"><title>${r.month}: ${r.activity} activity events</title></rect>
      <text x="${x0 + w}" y="${H - 8}" text-anchor="middle">${MON[+r.month.slice(5) - 1]}</text>`;
    })}</svg>
    <div class="row small muted" style="gap:18px"><span><i style="display:inline-block;width:11px;height:11px;border-radius:4px;background:#8b7cf6;margin-right:6px"></i>Tickets created</span><span><i style="display:inline-block;width:11px;height:11px;border-radius:4px;background:#5fcfa6;margin-right:6px"></i>Investigation activity</span></div>`;
}

/* ---------- global click/input delegation ---------- */
const ACT = {};   // data-act handlers
const CHG = {};   // data-change handlers (change event)
const INP = {};   // data-input handlers (input event)
document.addEventListener('click', async e => {
  S.lastActive = Date.now();
  const t = e.target.closest('[data-act]');
  if (!t) return;
  const a = t.dataset.act;
  if (a === 'overlay-close') { if (e.target === t) closeModal(); return; }
  if (a === 'cb-yes' || a === 'cb-no') { closeModal(); window.__cb && window.__cb(a === 'cb-yes'); return; }
  if (ACT[a]) { try { await ACT[a](t, e); } catch (err) { fail(err); } }
});
document.addEventListener('change', async e => { const t = e.target.closest('[data-change]'); if (t && CHG[t.dataset.change]) { try { await CHG[t.dataset.change](t, e); } catch (err) { fail(err); } } });
document.addEventListener('input', e => { S.lastActive = Date.now(); const t = e.target.closest('[data-input]'); if (t && INP[t.dataset.input]) INP[t.dataset.input](t, e); });
document.addEventListener('keydown', e => { S.lastActive = Date.now(); if (e.key === 'Escape') { closeModal(); closeViewer && closeViewer(); } });
function debounce(fn, ms = 250) { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => fn(...a), ms); }; }
