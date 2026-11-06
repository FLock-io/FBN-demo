/* Redirect retired screen addresses while preserving source context. */
(() => {
  const query = new URLSearchParams(location.search);
  let destination = '/';
  if (location.pathname.startsWith('/observatory/')) destination = '/observatory/index.html';
  else if (location.pathname === '/plugin.html') destination = '/batch-review/index.html';
  destination += (query.toString() ? '?' + query : '') + (location.hash || '');
  const link = document.getElementById('redirect-link');
  if (link) link.href = destination;
  location.replace(destination);
})();
