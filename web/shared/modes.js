/* Shared product tabs. Data source is a separate choice from the current page. */
(() => {
  const legacyAnalytics = ['/task-analytics.html','/task-analytics/index.html','/task-analytics/','/analytics.html'].includes(location.pathname);
  if (legacyAnalytics) {
    const query = new URLSearchParams(location.search);
    if (!query.has('configure')) query.set('configure','1');
    const destination = '/?' + query + (location.hash || '');
    const fallback = document.getElementById('merged-analytics-link');
    if (fallback) fallback.href = destination;
    location.replace(destination);
    return;
  }
  const dashboard = location.pathname.startsWith('/observatory/');
  const taskSummary = location.pathname==='/batch-review/index.html' || location.pathname==='/batch-review/' || location.pathname==='/plugin.html';
  const page = dashboard ? 'dashboard' : location.pathname==='/workflow.html' ? 'workflow' : taskSummary ? 'task-summary' : 'analytics';
  const root = document.querySelector('.shell');
  if (!root) return;
  const query=new URLSearchParams(location.search);let saved={};
  try{saved=JSON.parse(sessionStorage.getItem('fbn-tracking-state')||'{}');}catch(_){}
  const sources=['community','personal','demo','enriched'];
  const source=sources.includes(query.get('source'))?query.get('source'):'demo';
  const explicitMode=['actual','synthetic'].includes(query.get('mode'))?query.get('mode'):null;
  const savedMode=['actual','synthetic'].includes(saved.mode)?saved.mode:'actual';
  const mode=dashboard?(source==='personal'?'actual':source==='enriched'?'synthetic':explicitMode||'synthetic'):explicitMode||savedMode;
  const context=new URLSearchParams({mode,source});
  for(const key of ['start','end','project']){const value=query.get(key)||saved[key];if(value)context.set(key,value);}
  const nav = document.createElement('nav');
  nav.className = 'product-modes'; nav.setAttribute('aria-label', 'FBN sections');
  const tabs=[['workflow','00','Overall workflow','/workflow.html'],['task-summary','01','task summary','/batch-review/index.html'],['analytics','02','task analytics','/'],['dashboard','03','FBN dashboard','/observatory/index.html']];
  const escape = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  nav.innerHTML=tabs.map(([id,number,label,href])=>`<a href="${escape(href+'?'+context)}" data-section="${id}" ${page===id?'aria-current="page"':''}><b>${number}</b><span>${id==='workflow'||id==='task-summary'?'- ':''}${label}</span></a>`).join('');
  root.prepend(nav);
  document.body.dataset.productMode = page;
  if (dashboard) {
    const note=document.querySelector('.top small');
    if(note)note.textContent = 'FBN dashboard · local demonstration';
  }
  if(page==='workflow'||page==='task-summary'||page==='analytics'){
    for(const a of document.querySelectorAll('a[href="/"],a[href="/observatory/index.html"],a[href="/workflow.html"],a[href="/plugin.html"],a[href="/batch-review/index.html"]'))a.href=a.getAttribute('href')+'?'+context;
    for(const a of document.querySelectorAll('a[href="/task-analytics.html"],a[href="/task-analytics/index.html"],a[href="/analytics.html"]'))a.href='/?'+context+'&configure=1';
  }
})();
