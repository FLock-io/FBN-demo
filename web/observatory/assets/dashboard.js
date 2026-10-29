/* Product shell for the incorporated Observatory pages. */
(() => {
  // Old concept addresses now lead to the consolidated dashboard.
  if (document.body.dataset.view !== 'index') {
    location.replace('/observatory/index.html' + location.search + (location.hash || ''));
    return;
  }
  const pages=[['index','Overview'],['01-task-atlas','Task atlas'],['02-interaction-lens','Interaction lens'],['03-value-frontier','Value frontier'],['04-comparison-lab','Comparison lab'],['05-plugin-companion','Enrichment companion'],['06-community-experience','Community experience']];
  const page=document.body.dataset.view, query=new URLSearchParams(location.search);
  // Preview is the default product experience, independent of local data availability.
  // Keep the original community URLs as aliases for the complete conceptual demo.
  let source=query.get('source');
  if(source==='community')source='demo';
  if(!['demo','personal','enriched'].includes(source))source='demo';
  const personal=source!=='demo', main=document.querySelector('#app');
  const trackingMode=personal?(source==='enriched'?'synthetic':'actual'):
    (['actual','synthetic'].includes(query.get('mode'))?query.get('mode'):'synthetic');
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const controls=document.createElement('section');controls.className='dashboard-controls';
  controls.setAttribute('aria-label','Dashboard view');
  controls.innerHTML=`<div class="toolbar"><label>Dashboard view<select id="dashboard-source"><option value="demo">Conceptual preview · full features</option><option value="personal">My enriched usage · saved data</option><option value="enriched">Saved enrichment demo · fictional</option></select></label><label>From<input type="date" id="dashboard-start"></label><label>Through<input type="date" id="dashboard-end"></label><button id="dashboard-apply">Apply / refresh</button><span id="dashboard-scope" class="badge ${personal&&source==='personal'?'observed':'synthetic'}"></span></div><p class="small muted" id="dashboard-source-note"></p>`;
  document.querySelector('.dashboard-nav').before(controls);
  document.querySelector('#dashboard-source').value=source;
  for(const key of ['start','end'])document.querySelector('#dashboard-'+key).value=query.get(key)||'';
  document.querySelector('.dashboard-nav').innerHTML=pages.map(([id,label])=>`<a href="${id}.html" ${id===page?'aria-current="page"':''}>${label}</a>`).join('');
  function carryLinks(){
    const params=new URLSearchParams({source,mode:trackingMode});
    if(query.get('project'))params.set('project',query.get('project'));
    for(const key of ['start','end'])if(document.querySelector('#dashboard-'+key).value)params.set(key,document.querySelector('#dashboard-'+key).value);
    for(const a of document.querySelectorAll('a[href]')){
      const url=new URL(a.getAttribute('href'),location.href);
      if(url.origin===location.origin&&url.pathname.startsWith('/observatory/')&&url.pathname.endsWith('.html'))a.href=url.pathname+'?'+params;
      if(url.origin===location.origin&&['/workflow.html','/plugin.html','/batch-review/index.html','/task-analytics.html','/task-analytics/index.html','/analytics.html'].includes(url.pathname)){
        const context=new URLSearchParams(params);context.set('mode',trackingMode);
        a.href=url.pathname+'?'+context;
      }
      if(url.origin===location.origin&&url.pathname==='/'&&!url.search){
        const tracking=new URLSearchParams({mode:trackingMode,source});
        for(const key of ['start','end','project'])if(params.has(key))tracking.set(key,params.get(key));
        a.href='/?'+tracking;
      }
    }
  }
  function navigate(){
    const selected=document.querySelector('#dashboard-source').value;
    const params=new URLSearchParams({source:selected,mode:selected==='personal'?'actual':selected==='enriched'?'synthetic':trackingMode});
    for(const key of ['start','end'])if(document.querySelector('#dashboard-'+key).value)params.set(key,document.querySelector('#dashboard-'+key).value);
    location.href=location.pathname+'?'+params;
  }
  document.querySelector('#dashboard-source').onchange=navigate;
  document.querySelector('#dashboard-apply').onclick=navigate;
  const scope=document.querySelector('#dashboard-scope'),note=document.querySelector('#dashboard-source-note');
  scope.textContent=!personal?'Full conceptual preview · illustrative data':source==='enriched'?'Fictional tasks + saved demo enrichment':'Personal evidence · one local participant';
  note.textContent=!personal?'Explore every original concept and interaction with illustrative data. Local collection and saved ratings are not required. Preview dates are illustrative; feedback stays on this page.':source==='enriched'?'Saved-data view: fictional captured sessions and persistent enrichment. Choose Conceptual preview to demonstrate the complete intended interface.':'Saved-data view: your captured tasks and feedback. Choose Conceptual preview to explore every intended feature using illustrative data.';
  for(const input of controls.querySelectorAll('input'))input.disabled=!personal;
  const foot=document.querySelector('.footer span');
  foot.textContent=personal?'Local saved enrichment · reported model labels · descriptive comparisons':'Complete conceptual preview · illustrative data · page-only feedback';
  function script(path){return new Promise((resolve,reject)=>{const tag=document.createElement('script');tag.src=path;tag.onload=resolve;tag.onerror=()=>reject(Error('A dashboard asset could not load.'));document.body.append(tag);});}
  async function boot(){
    main.innerHTML='<div class="dashboard-loading" role="status">Loading model dashboard…</div>';
    if(!personal){
      await script('assets/community.js');await script('assets/app.js');
      const intro=document.querySelector('.intro');
      if(intro){const link=document.createElement('a');link.className='concept-action';link.href='/';link.textContent='Open task analytics →';intro.append(link);}
      carryLinks();return;
    }
    const params=new URLSearchParams({mode:trackingMode});
    for(const key of ['start','end'])if(query.get(key))params.set(key,query.get(key));
    const response=await fetch('/api/observatory?'+params),data=await response.json();
    if(!response.ok)throw Error(data.error||'Saved enrichment could not load.');
    for(const key of ['start','end'])document.querySelector('#dashboard-'+key).value=data.window[key];
    await script('assets/personal.js');
    window.FBNPersonalDashboard({data,page,source,pages,carryLinks});carryLinks();
  }
  boot().catch(e=>{main.innerHTML=`<div class="dashboard-error" role="alert"><h2>Dashboard data is unavailable</h2><p>${escape(e.message)}</p><p>The data source has not been replaced by fictional results.</p><a href="/">Return to task analytics</a></div>`;});
})();
