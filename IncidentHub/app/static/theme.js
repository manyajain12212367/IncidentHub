/* Applies the cached theme before first paint (the database copy in Settings is the source of truth). */
(function () {
  var t = 'light';
  try { t = localStorage.getItem('ih_theme') || 'light'; } catch (e) {}
  if (t === 'system') t = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', t);
})();
