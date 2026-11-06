/* Frozen snapshot: static reads only, no local persistence or live API transport. */
(() => {
  'use strict';
  window.FBN_HOSTED = true;
  window.FBN_SNAPSHOT = true;
  const restricted = document.currentScript?.dataset.restricted === 'true';
  window.FBN_RESTRICTED_SNAPSHOT = restricted;
  const nativeFetch = window.fetch.bind(window);
  const query = new URLSearchParams(location.search);
  query.set('mode','actual'); query.set('source','personal'); query.delete('configure');
  history.replaceState(null,'',location.pathname+'?'+query+location.hash);
  const json = async path => {
    const response = await nativeFetch(path,{cache:'no-store'});
    if (!response.ok) throw Error('Snapshot data could not be loaded.');
    return response.json();
  };
  const paths = restricted
    ? {'/api/dashboard/submissions':'/snapshot/submissions.json'}
    : {'/api/task-analytics/latest':'/snapshot/analytics.json','/api/session-analytics/latest':'/snapshot/analytics.json','/api/analytics/latest':'/snapshot/analytics.json','/api/observatory':'/snapshot/dashboard.json'};
  window.fetch = (input,options={}) => {
    const url = new URL(typeof input === 'string' ? input : input.url,location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith('/api/')) return nativeFetch(input,options);
    const method = (options.method || input?.method || 'GET').toUpperCase();
    if (method === 'GET' && paths[url.pathname]) return nativeFetch(paths[url.pathname],{cache:'no-store',signal:options.signal});
    return Promise.resolve(new Response(JSON.stringify({error:'This snapshot is read-only. This operation is unavailable.'}),{status:405,headers:{'Content-Type':'application/json',Allow:'GET'}}));
  };
  window.createSnapshotBatchReview = () => {
    let selected;
    return {readOnly:true, async request(path) {
      const url = new URL(path,location.href);
      if (url.pathname === '/api/config') return {default_folder:'Frozen snapshot'};
      if (url.pathname === '/api/open-folder' || url.pathname === '/api/batch') {
        selected = await json('/snapshot/index.json');
        return {batch_id:'snapshot',folder:'Frozen snapshot',output:'',files:selected.files,restricted_files:restricted ? selected.files : [],result:{reviews:selected.reviews || {}}};
      }
      if (url.pathname.startsWith('/api/document/')) {
        if (!selected) selected = await json('/snapshot/index.json');
        const filename = decodeURIComponent(url.pathname.slice('/api/document/'.length));
        const entry = selected.documents?.[filename];
        if (!entry || !/^summaries\/[a-f0-9]{64}\.json$/.test(entry.path)) throw Error('Summary is not included in this snapshot.');
        const response = await nativeFetch('/snapshot/'+entry.path,{cache:'no-store'});
        if (!response.ok) throw Error('Snapshot summary could not be loaded.');
        const bytes = await response.arrayBuffer();
        const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),byte => byte.toString(16).padStart(2,'0')).join('');
        if (digest !== entry.sha256) throw Error('Snapshot summary content hash does not match the manifest.');
        return {document:JSON.parse(new TextDecoder().decode(bytes)),sha256:entry.source_sha256 || entry.sha256,shared_copy_modified:Boolean(entry.source_sha256 && entry.source_sha256 !== entry.sha256)};
      }
      throw Error('This snapshot is read-only.');
    },attach() {}};
  };
  document.addEventListener('DOMContentLoaded',async () => {
    const banner = document.createElement('section'); banner.className='hosted-demo-banner';
    const copy=document.createElement('div'),title=document.createElement('strong'),note=document.createElement('span');
    title.textContent='Read-only snapshot';
    note.textContent='Frozen data. Changes appear only after a new snapshot is exported and deployed. Recipients can download and retain data they can view.';
    copy.append(title,note);banner.append(copy);document.querySelector('.shell')?.prepend(banner);
    try { const manifest=await json('/snapshot/manifest.json');title.textContent+=' · '+new Date(manifest.exported_at).toLocaleString('en-GB',{timeZone:'Asia/Shanghai'})+' (Asia/Shanghai)'; }
    catch (_) { title.textContent+=' · date unavailable'; }
    const hero=document.querySelector('.intro .lede');if(hero)hero.textContent=restricted ? 'Inspect frozen summaries, saved analysis, and human reviews.' : 'Inspect the selected frozen summaries, conversation and tool evidence, and matching saved human reviews.';
    const subtitle=document.querySelector('.review-heading + div');if(subtitle)subtitle.textContent='Inspect frozen saved summaries and their matching human reviews.';
    const dashboardNote=document.querySelector('.top small');if(dashboardNote)dashboardNote.textContent='FBN dashboard · frozen snapshot';
    if (location.pathname === '/workflow.html') {
      if (hero) hero.textContent = 'Browse the frozen summaries, inspect saved analysis, and compare activity and feedback.';
      const steps = [
        ['capture-title', 'Inspect saved summaries', 'Browse the summaries included in this snapshot.', [
          restricted ? 'Inspect work dates and model configurations' : 'Inspect saved requests, outputs and available conversations', 'Read saved human reviews',
        ], 'Frozen summaries', 'The snapshot contains the selected summaries and their saved reviews.'],
        ['enrich-title', 'Explore saved session analysis', 'Browse the analysis included in this snapshot.', [
          'See the category and difficulty breakdown', restricted ? 'Inspect saved session findings' : 'Inspect saved session findings and evidence', 'Review coverage and saved feedback',
        ], 'Frozen analysis', 'Human reviews and automatic assessments appear separately.'],
        ['dashboard-title', 'Compare usage and feedback', 'Explore saved experience by model configuration.', [
          'Inspect saved work-turn activity and review scores', 'Compare model and reasoning configurations',
        ], 'Frozen dashboard', 'The dashboard uses the saved activity and feedback included in this snapshot.'],
      ];
      for (const [id, title, purpose, items, label, note] of steps) {
        const heading = document.getElementById(id);
        const step = heading.closest('.workflow-step');
        heading.textContent = title;
        step.querySelector('.workflow-purpose').textContent = purpose;
        step.querySelector('ul').replaceChildren(...items.map(text => {
          const item = document.createElement('li');
          item.textContent = text;
          return item;
        }));
        step.querySelector('.workflow-context span').textContent = label;
        step.querySelector('.workflow-context p').textContent = note;
      }
    }
  });
})();
