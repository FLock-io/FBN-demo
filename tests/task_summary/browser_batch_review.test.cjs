const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('node:fs');const vm=require('node:vm');const {webcrypto}=require('node:crypto');
test('hosted folder review reads, validates, retains neutral and reimports feedback without network',async()=>{
 const elements=new Map();const element=()=>({addEventListener(){},click(){},setAttribute(){},textContent:''});
 const input=element();const root={append(){},querySelector(id){if(!elements.has(id))elements.set(id,element());return elements.get(id)}};
 const context={window:{addEventListener(){}},document:{createElement:()=>input},crypto:webcrypto,TextEncoder,Map,Array,JSON,Date,Error,confirm:()=>true};
 vm.createContext(context);vm.runInContext(fs.readFileSync('web/task-summary/browser.js','utf8'),context);
 const adapter=context.window.createBrowserBatchReview(root);let loaded,mode;adapter.attach(async(data,reviewMode)=>{loaded=data;mode=reviewMode});
 const text=JSON.stringify({schema:'fbn-session-summary-1',summary_id:'fictional',revision:1});
 const file=(name,body)=>({name,size:body.length,webkitRelativePath:'fictional/'+name,text:async()=>body});
 input.files=[file('session-one.json',text),file('comparison.json','{}')];await input.onchange();assert.equal(loaded.files.length,1);assert.equal(mode,'folder');
 const doc=await adapter.request('/api/document/session-one.json');
 const payload={file:'session-one.json',source_sha256:doc.sha256,will_use:false,happy_with_work:'neutral',worked_score:4};
 const saved=await adapter.request('/api/review',{body:JSON.stringify(payload)});assert.equal(saved.reviews['session-one.json'].happy_with_work,'neutral');
 assert.equal(adapter.hasPendingReview(),true);
 await assert.rejects(adapter.request('/api/review',{body:JSON.stringify({...payload,worked_score:7})}));
 input.files=[file('session-one.json',text),file('batch-review-result.json',JSON.stringify(saved))];await input.onchange();assert.equal(loaded.result.reviews['session-one.json'].will_use,false);
 assert.equal(adapter.hasPendingReview(),false);
});

test('single summary reader accepts legacy files, prevents collisions, and reimports its own review',async()=>{
 const root={append(){},querySelector(){return {}}};
 const context={window:{addEventListener(){}},document:{createElement:()=>({setAttribute(){}})},crypto:webcrypto,TextEncoder,Map,Array,JSON,Date,Error,confirm:()=>true};
 vm.createContext(context);vm.runInContext(fs.readFileSync('web/task-summary/browser.js','utf8'),context);
 const adapter=context.window.createBrowserBatchReview(root);
 const file=(name,body)=>({name,size:body.length,text:async()=>body});
 const legacy=JSON.stringify({schema:'fbn-task-summary-0',summary_id:'legacy-summary',revision:2,nature:{description:{initial_request:'old task'}}});
 const loaded=await adapter.loadSingleFile(file('legacy.json',legacy));
 assert.equal(loaded.files.length,1);assert.equal(loaded.files[0],'legacy.json');
 const document=await adapter.request('/api/document/legacy.json');
 const review={file:'legacy.json',source_sha256:document.sha256,will_use:true,happy_with_work:'positive',worked_score:5};
 const saved=await adapter.request('/api/review',{body:JSON.stringify(review)});
 assert.equal(saved.reviews['legacy.json'].summary_id,'legacy-summary');
 const resumed=await adapter.loadSingleFiles([file('legacy.json',legacy),file('batch-review-result.json',JSON.stringify(saved))]);
 assert.equal(resumed.result.reviews['legacy.json'].worked_score,5);
 const changed=JSON.stringify({schema:'fbn-task-summary-0',summary_id:'legacy-summary',revision:3});
 const stale=await adapter.loadSingleFiles([file('legacy.json',changed),file('batch-review-result.json',JSON.stringify(saved))]);
 assert.equal(stale.result.reviews['legacy.json'],undefined);
 await assert.rejects(adapter.loadSingleFiles([file('one.json',legacy),file('two.json',legacy)]),/Choose one summary JSON file/);
});

test('folder review keeps duplicate basenames distinct and reimports child and aggregate reviews', async () => {
 const input = {setAttribute() {}};
 const root = {append() {}, querySelector() {return null}};
 const context = {window: {addEventListener() {}}, document: {createElement: () => input},
                  crypto: webcrypto, TextEncoder, confirm: () => true};
 vm.createContext(context);
 vm.runInContext(fs.readFileSync('web/task-summary/browser.js', 'utf8'), context);
 const adapter = context.window.createBrowserBatchReview(root);
 let loaded;
 adapter.attach(async data => {loaded = data});

 const file = (path, content) => {
  const body = JSON.stringify(content);
  return {name: path.split('/').at(-1), size: body.length, webkitRelativePath: 'fictional/' + path, text: async () => body};
 };
 const summary = id => ({schema: 'fbn-session-summary-1', summary_id: id, revision: 1});
 const direct = 'first/summary.json';
 const deep = 'second/deeper/summary.json';
 const files = [file(direct, summary('first')), file(deep, summary('second')),
                {name: 'notes.txt', text: async () => {throw Error('Unrelated files must not be read')}}];
 const choose = async extra => {input.files = [...files, ...extra]; await input.onchange()};
 const document = name => adapter.request('/api/document/' + encodeURIComponent(name));
 const save = (name, digest, score) => adapter.request('/api/review', {body: JSON.stringify({
  file: name, source_sha256: digest, will_use: true, happy_with_work: 'positive', worked_score: score,
 })});

 await choose([]);
 assert.deepEqual(Array.from(loaded.files), [direct, deep]);
 const first = await document(direct);
 const second = await document(deep);
 assert.equal(first.document.summary_id, 'first');
 assert.equal(second.document.summary_id, 'second');

 const childSidecar = file('second/deeper/batch-review-result.json', {schema: 'fbn-batch-review-1', reviews: {
  'summary.json': {source_sha256: second.sha256, worked_score: 2},
 }});
 await choose([childSidecar]);
 assert.equal(loaded.result.reviews[deep].worked_score, 2);
 assert.equal(loaded.result.reviews[direct], undefined);

 await save(direct, first.sha256, 4);
 const saved = await save(deep, second.sha256, 5);
 await choose([file('batch-review-result.json', saved), childSidecar]);
 assert.equal(loaded.result.reviews[direct].worked_score, 4);
 assert.equal(loaded.result.reviews[deep].worked_score, 5);

 const stale = {...saved, reviews: {...saved.reviews, [deep]: {...saved.reviews[deep], source_sha256: first.sha256}}};
 await choose([childSidecar, file('batch-review-result.json', stale)]);
 assert.equal(loaded.result.reviews[deep].worked_score, 2);
});

test('folder replacement delegates the unsaved-review decision to the page once',async()=>{
 const input={setAttribute(){},click(){}};
 const root={append(){},querySelector(){return {addEventListener(){},textContent:''}}};
 const context={window:{addEventListener(){}},document:{createElement:()=>input},crypto:webcrypto,TextEncoder,Map,Array,JSON,Date,Error,confirm:()=>{throw Error('adapter confirmation should not run when page approval is supplied')}};
 vm.createContext(context);vm.runInContext(fs.readFileSync('web/task-summary/browser.js','utf8'),context);
 const adapter=context.window.createBrowserBatchReview(root);let installs=0,approvals=0;
 adapter.attach(async()=>{installs++},()=>{approvals++;return false});
 input.files=[{name:'summary.json',size:2,webkitRelativePath:'folder/summary.json',text:async()=>'{"schema":"fbn-task-summary-1"}'}];
 await input.onchange();assert.equal(approvals,1);assert.equal(installs,0);
});

test('blank-slate reset releases summaries and reviews and permits a fresh import',async()=>{
 const input={setAttribute(){},value:'selected'};
 const root={append(){},querySelector(){return {}}};
 const context={window:{addEventListener(){}},document:{createElement:()=>input},crypto:webcrypto,TextEncoder,Map,Array,JSON,Date,Error};
 vm.createContext(context);vm.runInContext(fs.readFileSync('web/task-summary/browser.js','utf8'),context);
 const adapter=context.window.createBrowserBatchReview(root);
 const file=name=>({name,size:36,text:async()=>JSON.stringify({schema:'fbn-session-summary-1',summary_id:name,revision:1})});
 await adapter.loadSingleFile(file('session-old.json'));
 const old=await adapter.request('/api/document/session-old.json');
 await adapter.request('/api/review',{body:JSON.stringify({file:'session-old.json',source_sha256:old.sha256,will_use:true,happy_with_work:'positive',worked_score:5})});
 assert.equal(adapter.hasPendingReview(),true);
 adapter.reset();
 assert.equal(adapter.hasPendingReview(),false);
 assert.equal(input.value,'');
 await assert.rejects(adapter.request('/api/batch'),/Choose a summary file or folder to begin/);
 await assert.rejects(adapter.request('/api/document/session-old.json'),/Summary not found/);
 const fresh=await adapter.loadSingleFile(file('session-new.json'));
 assert.deepEqual(Array.from(fresh.files),['session-new.json']);
 assert.equal(Object.keys(fresh.result.reviews).length,0);
});
