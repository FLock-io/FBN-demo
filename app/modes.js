/* Shared product tabs. Data source is a separate choice from the current page. */
(() => {
  const dashboard = location.pathname.startsWith('/observatory/');
  const page = dashboard ? 'dashboard' : location.pathname==='/workflow.html' ? 'workflow' : location.pathname==='/plugin.html' ? 'plugin' : 'tracking';
  const root = document.querySelector('.shell');
  const nav = document.createElement('nav');
  nav.className = 'product-modes'; nav.setAttribute('aria-label', 'FBN sections');
  const tabs=[['workflow','00','Overall workflow','/workflow.html'],['plugin','01','FBN - plugin component','/plugin.html'],['tracking','02','Usage enrichment','/'],['dashboard','03','FBN dashboard','/observatory/index.html']];
  nav.innerHTML=tabs.map(([id,number,label,href])=>`<a href="${href}" data-section="${id}" ${page===id?'aria-current="page"':''}><b>${number}</b><span>${id==='workflow'||id==='plugin'?'- ':''}${label}</span></a>`).join('');
  root.prepend(nav);
  document.body.dataset.productMode = page;
  if (dashboard) {
    document.querySelector('.top small').textContent = 'FBN dashboard · local demonstration';
  }
  if(page==='workflow'||page==='plugin'){
    const query=new URLSearchParams(location.search);let saved={};
    try{saved=JSON.parse(sessionStorage.getItem('fbn-tracking-state')||'{}');}catch(_){}
    const mode=['actual','synthetic'].includes(query.get('mode'))?query.get('mode'):saved.mode||'actual';
    const source=['community','personal','demo'].includes(query.get('source'))?query.get('source'):mode==='synthetic'?'demo':'personal';
    const tracking=new URLSearchParams({mode}),model=new URLSearchParams({source});
    for(const key of ['start','end']){const value=query.get(key)||saved[key];if(value){tracking.set(key,value);model.set(key,value);}}
    for(const a of document.querySelectorAll('a[href="/"]'))a.href='/?'+tracking;
    for(const a of document.querySelectorAll('a[href="/observatory/index.html"]'))a.href='/observatory/index.html?'+model;
    const context=new URLSearchParams(tracking);context.set('source',source);
    for(const a of document.querySelectorAll('a[href="/workflow.html"],a[href="/plugin.html"]'))a.href=a.getAttribute('href')+'?'+context;
  }
})();
