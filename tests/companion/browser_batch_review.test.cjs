const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('node:fs');const vm=require('node:vm');const {webcrypto}=require('node:crypto');
test('hosted folder review reads, validates, retains neutral and reimports feedback without network',async()=>{
 const elements=new Map();const element=()=>({addEventListener(){},click(){},setAttribute(){},textContent:''});
 const input=element();const root={append(){},querySelector(id){if(!elements.has(id))elements.set(id,element());return elements.get(id)}};
 const context={window:{addEventListener(){}},document:{createElement:()=>input},crypto:webcrypto,TextEncoder,Map,Array,JSON,Date,Error,confirm:()=>true};
 vm.createContext(context);vm.runInContext(fs.readFileSync('web/batch-review/browser.js','utf8'),context);
 const adapter=context.window.createBrowserBatchReview(root);let loaded;adapter.attach(async data=>loaded=data);
 const text=JSON.stringify({schema:'fbn-session-summary-1',summary_id:'fictional',revision:1});
 const file=(name,body)=>({name,size:body.length,webkitRelativePath:'fictional/'+name,text:async()=>body});
 input.files=[file('session-one.json',text),file('comparison.json','{}')];await input.onchange();assert.equal(loaded.files.length,1);
 const doc=await adapter.request('/api/document/session-one.json');
 const payload={file:'session-one.json',source_sha256:doc.sha256,will_use:false,happy_with_work:'neutral',worked_score:4};
 const saved=await adapter.request('/api/review',{body:JSON.stringify(payload)});assert.equal(saved.reviews['session-one.json'].happy_with_work,'neutral');
 await assert.rejects(adapter.request('/api/review',{body:JSON.stringify({...payload,worked_score:7})}));
 input.files=[file('session-one.json',text),file('batch-review-result.json',JSON.stringify(saved))];await input.onchange();assert.equal(loaded.result.reviews['session-one.json'].will_use,false);
});
