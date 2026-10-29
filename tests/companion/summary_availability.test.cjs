const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function page({rejectMutation=false}={}) {
  class Element {
    constructor() { this.children=[]; this.value=''; this.textContent=''; this.disabled=false; this.checked=false; this.resetCount=0; this.classList={toggle(){}}; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children=[...children]; }
    setAttribute() {}
    querySelector() { return null; }
    reset() { this.resetCount++; }
    get options() { return this.children; }
  }
  const elements=new Map();
  const element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const root={querySelector:selector=>element(selector.match(/\[id="(.*)"\]/)[1]),querySelectorAll:()=>[]};
  const names=['session-one.json','task-two.json','session-three.json'];
  const docs=names.map((name,i)=>({sha256:'sha-'+i,document:{schema:i===1?'fbn-task-summary-1':'fbn-session-summary-1',capture:{state:'final'},conversation:{messages:[]}}}));
  const files=names.map((filename,i)=>({filename,sha256:'sha-'+i,eligible:i!==1,available:false}));
  const availability=()=>({files:files.map(file=>({...file})),available_count:files.filter(file=>file.available).length,total_count:files.length,eligible_count:2,global_available_count:2+files.filter(file=>file.available).length});
  const calls=[];
  let confirms=0;
  const context={window:{addEventListener(){},scrollTo(){}},document:{createElement:()=>new Element()},sessionStorage:{getItem(){},setItem(){},removeItem(){}},confirm(){confirms++;return true;},Map,Array,JSON,Error,Object,URL,setTimeout,
    fetch:async(path,options={})=>{
      const payload=options.body?JSON.parse(options.body):{};calls.push({path,payload,headers:options.headers});
      let result;
      if(path==='/api/batch-review/config')result={token:'token',default_folder:'/source'};
      else if(path==='/api/task-library/settings')result={default_folder:'/source',start_blank:false};
      else if(path==='/api/task-library/sessions')result={folder:'/managed',session_summary_count:2,files:[]};
      else if(path==='/api/batch-review/open-folder')result={batch_id:'batch',folder:'/source',output:'/source/batch-review-result.json',files:names,result:{reviews:{'session-one.json':{source_sha256:'sha-0',will_use:true,happy_with_work:'positive',worked_score:5}}}};
      else if(path.startsWith('/api/batch-review/document/'))result=docs[names.indexOf(decodeURIComponent(path.split('/document/')[1].split('?')[0]))];
      else if(path==='/api/task-library/availability/status')result=availability();
      else if(path==='/api/task-library/availability'){
        if(rejectMutation)return {ok:false,json:async()=>({error:'Source changed.'})};
        for(const name of payload.filenames||[])files.find(file=>file.filename===name).available=payload.enabled;
        result=availability();
      } else throw Error('Unexpected request '+path);
      return {ok:true,json:async()=>result};
    }};
  vm.createContext(context);vm.runInContext(fs.readFileSync('web/batch-review/review.js','utf8'),context);
  await context.window.initBatchReview(root,'/api/batch-review');
  return {element,calls,get confirms(){return confirms;}};
}

test('availability toggle saves exact current source without clearing an unsaved review',async()=>{
  const ui=await page();
  // The first unreviewed summary is a task; open the reviewed session first.
  await ui.element('jump').onchange({target:{value:'session-one.json'}});
  assert.equal(ui.element('library-count').textContent,'0 out of 3 summaries available for session analytics');
  assert.equal(ui.element('analytics-global-count').textContent,'Analytics currently includes 2 summaries across all selected folders.');
  ui.element('review').onchange();
  ui.element('raw').textContent='retained evidence';
  const resets=ui.element('review').resetCount;
  await ui.element('session-analytics-available').onchange({target:{checked:true}});
  const call=ui.calls.find(call=>call.path==='/api/task-library/availability');
  assert.deepEqual(JSON.parse(JSON.stringify(call.payload)),{batch_id:'batch',filenames:['session-one.json'],source_sha256:{'session-one.json':'sha-0'},enabled:true});
  assert.equal(call.headers['X-Review-Token'],'token');
  assert.equal(ui.element('session-analytics-available').checked,true);
  assert.equal(ui.element('library-count').textContent,'1 out of 3 summaries available for session analytics');
  assert.equal(ui.element('review').resetCount,resets);
  assert.equal(ui.element('status').textContent,'Unsaved answers');
  assert.equal(ui.element('raw').textContent,'retained evidence');
  assert.equal(ui.confirms,0);
});

test('make all includes eligible sessions only and never reloads the batch',async()=>{
  const ui=await page();
  const resets=ui.element('review').resetCount;
  await ui.element('make-all-available').onclick();
  const call=ui.calls.find(call=>call.path==='/api/task-library/availability');
  assert.deepEqual(Array.from(call.payload.filenames),['session-one.json','session-three.json']);
  assert.equal(ui.element('library-count').textContent,'2 out of 3 summaries available for session analytics');
  assert.equal(ui.element('make-all-available').disabled,true);
  assert.equal(ui.element('session-analytics-available').disabled,true);
  assert.match(ui.element('session-analytics-help').textContent,/Only finalized session summaries/);
  assert.equal(ui.element('review').resetCount,resets);
  assert.equal(ui.calls.filter(call=>call.path==='/api/batch-review/open-folder').length,1);
});

test('failed mutation restores saved checkbox and counts while preserving the displayed review',async()=>{
  const ui=await page({rejectMutation:true});
  await ui.element('jump').onchange({target:{value:'session-one.json'}});
  const resets=ui.element('review').resetCount;
  ui.element('session-analytics-available').checked=true;
  await ui.element('session-analytics-available').onchange({target:{checked:true}});
  assert.equal(ui.element('session-analytics-available').checked,false);
  assert.equal(ui.element('session-analytics-available').disabled,false);
  assert.equal(ui.element('library-count').textContent,'0 out of 3 summaries available for session analytics');
  assert.match(ui.element('library-status').textContent,/Source changed/);
  assert.equal(ui.element('review').resetCount,resets);
});

test('single-file availability preserves exact source bytes and reset releases them',async()=>{
  const {webcrypto}=require('node:crypto');
  const root={append(){},querySelector(){return {};}};
  const context={window:{addEventListener(){}},document:{createElement:()=>({setAttribute(){}})},crypto:webcrypto,TextEncoder,Map,Array,JSON,Date,Error};
  vm.createContext(context);vm.runInContext(fs.readFileSync('web/batch-review/browser.js','utf8'),context);
  const adapter=context.window.createBrowserBatchReview(root);
  const content=' { "schema": "fbn-session-summary-1", "summary_id": "example", "note": "中文" }\n';
  await adapter.loadSingleFile({name:'session-exact.json',size:Buffer.byteLength(content),text:async()=>content});
  const source=adapter.summaryFiles()[0];
  const document=await adapter.request('/api/document/session-exact.json');
  assert.equal(source.name,'session-exact.json');
  assert.equal(source.content,content);
  assert.equal(source.source_sha256,document.sha256);
  adapter.reset();
  assert.equal(adapter.summaryFiles().length,0);
});
