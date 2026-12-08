'use strict';
const NAV = [['#/dashboard', 'Dashboard', 'dash'], ['#/tickets', 'All Tickets', 'list'], ['#/new', 'New Ticket', 'plus'], ['#/artifacts', 'Artifacts', 'clip'],
  ['#/reports', 'Reports & Export', 'sheet'], ['#/notes', 'Quick Notes', 'note'], ['#/settings', 'Settings', 'sliders']];

function shell() {
  const collapsed = localStorage.getItem('ih_side') === '1';
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  const app = $('#app');
  app.classList.toggle('collapsed', collapsed);
  app.innerHTML = val(html`<aside class="side"><div class="side-inner"><div class="brand"><div class="logo">${icon('shield', 24)}</div><span>IncidentHub</span></div>
    <nav class="nav" aria-label="Main">${NAV.map(([h, l, i]) => html`<a href="${h}" data-nav="${h}" title="${l}">${icon(i, 20)}<span>${l}</span></a>`)}</nav>
    <div class="side-foot"><a class="nav-a btn sm" href="#" data-act="collapse" style="width:100%;justify-content:center">${icon('left', 16)}<span>Collapse</span></a></div></div></aside>
    <main class="main"><div class="top"><div class="search">${icon('search', 18)}<input id="gsearch" type="search" placeholder="Search all tickets…" aria-label="Search all tickets"></div><div class="spacer"></div>
      ${S.auth.pin_enabled ? html`<button class="btn icon" data-act="lock-now" title="Lock">${icon('lock', 18)}</button>` : ''}
      <button class="btn icon" data-act="theme-toggle" title="Switch light / dark mode" aria-label="Toggle theme">${icon(dark ? 'sun' : 'moon', 18)}</button>
      <button class="btn primary" data-act="nav" data-to="#/new">${icon('plus', 18)} New ticket</button></div><div id="view"></div></main>`);
}
ACT.collapse = (t, e) => { e.preventDefault(); const c = $('#app').classList.toggle('collapsed'); localStorage.setItem('ih_side', c ? '1' : '0'); };
ACT['theme-toggle'] = async () => {
  const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  await saveTheme(next); shell(); route();
};
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'gsearch') { resetFilters(); S.filters.q = e.target.value; go('#/tickets'); } });
document.addEventListener('submit', e => e.preventDefault());

async function route() {
  if (!$('#view')) return;
  const [path, query] = (location.hash || '#/dashboard').split('?');
  const p = path.replace(/^#\/?/, '').split('/');
  const base = '#/' + (p[0] || 'dashboard');
  $$('[data-nav]').forEach(a => a.classList.toggle('on', a.dataset.nav === base || (p[0] === 'edit' && a.dataset.nav === '#/tickets') || (p[0] === 'ticket' && a.dataset.nav === '#/tickets')));
  try {
    switch (p[0] || 'dashboard') {
      case 'dashboard': return await viewDashboard();
      case 'tickets': return await viewTickets();
      case 'new': return await viewForm(null, new URLSearchParams(query || ''));
      case 'edit': return await viewForm(Number(p[1]));
      case 'ticket': return await viewTicket(Number(p[1]), p[2] || 'overview');
      case 'artifacts': return await viewArtifacts();
      case 'reports': return await viewReports();
      case 'notes': return await viewNotes();
      case 'settings': return await viewSettings();
      default: return go('#/dashboard');
    }
  } catch (e) {
    if (e.status === 401) return;
    view(html`<div class="card"><h2>Something went wrong</h2><p>${e.message}</p><a class="btn" href="#/dashboard">Back to dashboard</a></div>`);
  }
}

async function boot(reroute) {
  try {
    S.auth = await api('/auth/status');
    if (S.auth.pin_enabled && !S.auth.unlocked) { showLock(); return; }
    $('#lock').classList.add('hidden');
    const [meta, settings] = await Promise.all([api('/meta'), api('/settings')]);
    S.meta = { ...S.meta, ...meta, labelMap: Object.fromEntries(meta.fields.map(f => [f.key, f.label])) };
    S.settings = settings; applyTheme(settings.theme);
    shell();
    if (reroute || true) route();
  } catch (e) {
    if (e.status !== 401) $('#app').innerHTML = `<main class="main"><div class="card"><h2>Cannot reach IncidentHub</h2><p>${esc(e.message)}</p></div></main>`;
  }
}
window.addEventListener('hashchange', route);
window.addEventListener('DOMContentLoaded', boot);
setInterval(() => {   // client-side idle lock (the server enforces the same limit)
  const m = S.auth && S.auth.lock_minutes;
  if (S.auth.pin_enabled && m > 0 && Date.now() - S.lastActive > m * 60000 && $('#lock').classList.contains('hidden')) ACT['lock-now']();
}, 15000);
