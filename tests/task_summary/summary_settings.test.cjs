const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function page(initialSettings, {rejectSettingsSave=false, snapshot=false}={}) {
  class Element {
    constructor() { this.children=[]; this.value=''; this.textContent=''; this.disabled=false; this.classList={toggle(){}}; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children=[...children]; }
    setAttribute() {}
    reset() {}
    get options() { return this.children; }
  }
  const elements = new Map();
  const element = id => { if (!elements.has(id)) elements.set(id,new Element()); return elements.get(id); };
  const root = {querySelector(selector) { const id = selector.match(/\[id="(.*)"\]/)?.[1]; return id ? element(id) : null; }, querySelectorAll() { return []; }};
  const calls=[];
  const stored=new Map([['fbn-session-review-folder','/old-tab-folder']]);
  let settings={...initialSettings};
  let items=[{id:'session-example.json',name:'session-example.json',schema:'fbn-session-summary-1'}];
  let selectedFolder='';
  const library=()=>({folder:'/managed/sessions',files:items});
  const context={window:{addEventListener(){},scrollTo(){}},document:{createElement:()=>new Element()},sessionStorage:{getItem:key=>stored.get(key),setItem:(key,value)=>stored.set(key,value),removeItem:key=>stored.delete(key)},confirm:()=>true,Map,Array,JSON,Error,URL,setTimeout,
    fetch: async(path,options={})=>{
      const payload=options.body?JSON.parse(options.body):{};
      calls.push({path,method:options.method||'GET',payload});
      let result;
      if(path==='/api/batch-review/config') result={token:'test-token',default_folder:'/legacy-default'};
      else if(path==='/api/task-library/sessions') result=library();
      else if(path==='/api/task-library/settings') {
        if(options.method==='POST'&&rejectSettingsSave) return {ok:false,json:async()=>({error:'Folder is unavailable.'})};
        if(options.method==='POST') settings={...settings,...payload};
        result=settings;
      } else if(path==='/api/task-library/reset') {
        items=[]; settings.start_blank=true; result={...library(),...settings};
      } else if(path==='/api/batch-review/open-folder') {
        selectedFolder=payload.folder;
        result={batch_id:'test-batch',folder:selectedFolder,output:selectedFolder+'/batch-review-result.json',files:['session-example.json'],result:{reviews:{}}};
      } else if(path.startsWith('/api/batch-review/document/')) result={sha256:'sha',document:{schema:'fbn-session-summary-1',conversation:{messages:[]}}};
      else throw Error('Unexpected request '+path);
      return {ok:true,json:async()=>result};
    }};
  vm.createContext(context);
  vm.runInContext(fs.readFileSync('web/task-summary/review.js','utf8'),context);
  const adapter = snapshot ? {
    readOnly:true,
    attach() {},
    request(path, options={}) {
      calls.push({path, method:options.method || 'GET'});
      if (path === '/api/config') return {default_folder:'/frozen'};
      if (path === '/api/open-folder') return {
        folder:'/frozen', batch_id:'frozen', files:['reviewed.json','unreviewed.json'],
        result:{reviews:{'reviewed.json':{source_sha256:'sha', will_use:false, happy_with_work:'neutral', worked_score:4}}},
      };
      if (path.startsWith('/api/document/')) return {sha256:'sha', document:{schema:'fbn-session-summary-1',conversation:{messages:[]}}};
      throw Error('Unexpected request '+path);
    },
  } : null;
  await context.window.initBatchReview(root,'/api/batch-review',adapter);
  return {element,calls,stored,settings};
}

test('saved default overrides the remembered folder and managed library on startup',async()=>{
  const ui=await page({default_folder:'/selected/default',start_blank:false});
  const open=ui.calls.find(call=>call.path==='/api/batch-review/open-folder');
  assert.equal(open.payload.folder,'/selected/default');
  assert.equal(ui.element('default-folder-input').value,'/selected/default');
  assert.equal(ui.element('position').textContent,'1 / 1');
});

test('saving a default updates the folder field while preserving the open review',async()=>{
  const ui=await page({default_folder:'/selected/default',start_blank:false});
  ui.element('raw').textContent='current evidence';
  ui.element('default-folder-input').value='/new/default';
  await ui.element('summary-settings-form').onsubmit({preventDefault(){}});
  assert.equal(ui.element('folder-input').value,'/new/default');
  assert.equal(ui.element('raw').textContent,'current evidence');
  assert.equal(ui.calls.filter(call=>call.path==='/api/batch-review/open-folder').length,1);
  ui.element('default-folder-input').value='';
  await ui.element('summary-settings-form').onsubmit({preventDefault(){}});
  assert.equal(ui.element('folder-input').value,'/managed/sessions');
  assert.equal(ui.calls.filter(call=>call.path==='/api/batch-review/open-folder').length,1);
});

test('a failed default save preserves the folder field',async()=>{
  const ui=await page({default_folder:'/selected/default',start_blank:false},{rejectSettingsSave:true});
  ui.element('default-folder-input').value='/unavailable';
  await ui.element('summary-settings-form').onsubmit({preventDefault(){}});
  assert.equal(ui.element('folder-input').value,'/selected/default');
  assert.equal(ui.element('summary-settings-status').textContent,'Folder is unavailable.');
});

test('reset clears displayed evidence and persists blank startup until a new load',async()=>{
  const ui=await page({default_folder:'/selected/default',start_blank:false});
  ui.element('raw').textContent='private evidence';
  await ui.element('reset-summary-data').onclick();
  assert.equal(ui.element('raw').textContent,'');
  assert.equal(ui.element('jump').options.length,0);
  assert.equal(ui.element('save').disabled,true);
  assert.equal(ui.element('export').disabled,true);
  assert.equal(ui.element('library-count').textContent,'0 out of 0 summaries available for session analytics');
  assert.equal(ui.stored.has('fbn-session-review-folder'),false);
  assert.match(ui.element('folder-status').textContent,/Blank slate/);
  assert.equal(ui.settings.default_folder,'/selected/default');
  assert.equal(ui.settings.start_blank,true);
  const blank=await page({default_folder:'/selected/default',start_blank:true});
  assert.equal(blank.calls.some(call=>call.path==='/api/batch-review/open-folder'),false);
  blank.element('folder-input').value='/chosen/again';
  await blank.element('folder-form').onsubmit({preventDefault(){}});
  // The form launches its async action; wait on the queued promise chain.
  await new Promise(resolve=>setImmediate(resolve));
  const resumed=blank.calls.find(call=>call.path==='/api/task-library/settings'&&call.method==='POST');
  assert.equal(resumed.payload.start_blank,false);
  assert.equal(blank.element('position').textContent,'1 / 1');
});

test('frozen summaries show saved answers without editable feedback or download controls',async()=>{
  const ui=await page({}, {snapshot:true});
  const values=ui.element('snapshot-review-values');
  await ui.element('previous').onclick();
  assert.equal(ui.element('review').hidden,true);
  assert.equal(values.hidden,false);
  assert.deepEqual(values.children.map(child=>child.textContent),[
    'Will I use this result?','No','Was I happy with the work?','Neutral','Did the result actually work?','4 / 5',
  ]);
  const reads=ui.calls.length;
  await ui.element('review').onsubmit({preventDefault(){}});
  ui.element('export').onclick();
  assert.equal(ui.calls.length,reads);
  await ui.element('next').onclick();
  assert.equal(values.hidden,true);
  assert.equal(values.children.length,0);
  assert.match(ui.element('status').textContent,/No matching human review/);
});
