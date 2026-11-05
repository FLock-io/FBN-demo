const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const source=fs.readFileSync('web/task-summary/review.js','utf8');
const fixture=()=>JSON.parse(execFileSync('python3',['-c',`import json
from fbn.session_analysis.submission import build_submission
from fbn.session_analysis.config import resolve_profile
print(json.dumps(build_submission({}, {'schema':'fbn-session-analytics-1','quality':{'processing_status':'complete'}}, resolve_profile(), [])))`],{encoding:'utf8'}));
const api=()=>{const context={window:{}};vm.createContext(context);vm.runInContext(source,context);return context.window.FBNRestrictedRecords;};

test('restricted reviewer shares canonical schema and rejects nested extras, private labels, malformed identities and impossible counts',()=>{
 const records=api();
 const expected=JSON.parse(execFileSync('python3',['-c','import json;from fbn.session_analysis.submission import SUBMISSION_SCHEMA;print(json.dumps(SUBMISSION_SCHEMA))'],{encoding:'utf8'}));
 assert.deepEqual(JSON.parse(JSON.stringify(records.schema)),expected);
 const record=fixture();records.validate(record);
 for(const change of [r=>r.source_sha256='PRIVATE_MARKER',r=>r.analytics.outcomes.acceptance.quote='PRIVATE_MARKER',r=>r.work_setup[0].model='PRIVATE_MODEL',r=>r.record_id='source-id',r=>r.work_setup[0].runtime_version='PRIVATE_PATH',r=>r.work_usage.total_tokens=Infinity,r=>r.quality.input_truncated=true,r=>r.tools={...r.tools,total_calls:2,counts_complete:true,counts:{terminal:1,file:0,search:0,browser:0,other:0}}]){
  const invalid=structuredClone(record);change(invalid);assert.throws(()=>records.validate(invalid));
 }
});

test('later structured feedback preserves random identity, increments revision, rejects stale versions, and needs no original dialogue',()=>{
 const records=api();const record=fixture();
 const feedback={source:'user_review',will_use:false,happy_with_work:'neutral',worked_score:4};
 const revised=records.feedback(record,feedback,record.revision);
 assert.equal(revised.record_id,record.record_id);assert.equal(revised.revision,record.revision+1);
 assert.equal(record.human_feedback,null);assert.deepEqual(JSON.parse(JSON.stringify(revised.human_feedback)),feedback);
 assert.throws(()=>records.feedback(revised,feedback,record.revision),/revision changed/);
 assert.throws(()=>records.feedback(record,{...feedback,reviewed_at:'PRIVATE_TIMESTAMP'},record.revision));
 assert.throws(()=>records.feedback(record,{...feedback,worked_score:6},record.revision));
 const skipped=records.feedback(record,null,record.revision);assert.equal(skipped.human_feedback,null);
});

test('restricted file selection, review and download bypass legacy library, source matching and model requests',async()=>{
 class Element{
  constructor(){this.children=[];this.value='';this.textContent='';this.disabled=false;this.checked=false;this.classList={toggle(){}};}
  append(...children){this.children.push(...children);}replaceChildren(...children){this.children=[...children];}
  setAttribute(){}reset(){}querySelector(){return null;}click(){downloads.push(this.download);}
  get options(){return this.children;}
 }
 const elements=new Map(),downloads=[],blobs=[],calls=[];
 const element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
 const root={querySelector:selector=>element(selector.match(/\[id="(.*)"\]/)[1]),querySelectorAll:()=>[]};
 const feedback={will_use:'false',happy_with_work:'neutral',worked_score:'4'};
 const context={window:{addEventListener(){},scrollTo(){}},document:{createElement:()=>new Element()},sessionStorage:{getItem(){},setItem(){},removeItem(){}},confirm:()=>true,Map,Array,JSON,Error,Object,Number,RegExp,setTimeout:()=>{},URL:{createObjectURL(blob){blobs.push(blob);return 'blob:fictional';},revokeObjectURL(){}},Blob,FormData:class{get(key){return feedback[key]??null;}},
  fetch:async(path,options={})=>{calls.push({path,options});let data;
   if(path==='/api/batch-review/config')data={token:'fictional'};
   else if(path==='/api/task-library/sessions')data={files:[]};
   else if(path==='/api/task-library/settings')data={start_blank:true};
   else throw Error('Unexpected private persistence or model request: '+path);
   return {ok:true,json:async()=>data};
  }};
 vm.createContext(context);vm.runInContext(source,context);await context.window.initBatchReview(root,'/api/batch-review');
 const before=calls.length,record=fixture(),body=JSON.stringify(record);
 const input=element('single-file-input');
 input.onchange({target:{files:[{name:'PRIVATE_FILENAME.json',size:body.length,text:async()=>body}],value:'selected'}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(element('single-file-status').textContent,/Loaded 1 restricted submission/);
 assert.equal(element('session-analytics-available').disabled,true);
 await element('review').onsubmit({preventDefault(){}});
 assert.match(element('status').textContent,/Automatic analysis was not rerun/);
 element('export').onclick();
 assert.equal(calls.length,before);assert.equal(downloads.length,1);
 const exported=JSON.parse(await blobs[0].text());
 assert.equal(exported.record_id,record.record_id);assert.equal(exported.revision,2);assert.equal(exported.human_feedback.happy_with_work,'neutral');
 assert.equal(JSON.stringify(exported).includes('PRIVATE_FILENAME'),false);
 assert.equal(Object.hasOwn(exported,'source_sha256'),false);
 assert.equal(Object.hasOwn(exported.human_feedback,'reviewed_at'),false);
});
