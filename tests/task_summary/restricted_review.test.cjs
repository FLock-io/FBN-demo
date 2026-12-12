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
 const legacy=structuredClone(record);
 delete legacy.timing.work_start_date;
 delete legacy.timing.work_date;
 records.validate(legacy);
 for(const invalidDate of ['2026-02-30','0000-01-01','2026-1-05','2026-11-05T10:00:00Z']){
  const invalid=structuredClone(record);invalid.timing.work_date=invalidDate;assert.throws(()=>records.validate(invalid));
 }
 const leapDate=structuredClone(record);leapDate.timing.work_date='2024-02-29';records.validate(leapDate);
 for(const change of [r=>r.source_sha256='PRIVATE_MARKER',r=>r.analytics.outcomes.acceptance.quote='PRIVATE_MARKER',r=>r.work_setup[0].model='/PRIVATE_MODEL',r=>r.record_id='source-id',r=>r.work_setup[0].runtime_version='PRIVATE_PATH',r=>r.work_usage.total_tokens=Infinity,r=>r.quality.input_truncated=true,r=>r.tools={...r.tools,total_calls:2,counts_complete:true,counts:{terminal:1,file:0,search:0,browser:0,other:0}}]){
  const invalid=structuredClone(record);change(invalid);assert.throws(()=>records.validate(invalid));
 }
});

test('restricted reviewer accepts recorded work model IDs without expanding evaluator IDs',()=>{
 const records=api();
 const record=fixture();
 record.setup_segments=[{segment:1,setup:structuredClone(record.work_setup[0]),work_turns:1,
  usage:structuredClone(record.work_usage),status_counts:{completed:1,interrupted:0,incomplete:0,unknown:0}}];
 for(const model of ['gpt-5.6-luna','gpt-5.5','future-model-v7.4-preview']){
  record.work_setup[0].model=model;
  record.setup_segments[0].setup.model=model;
  const validated=records.validate(record);
  assert.equal(validated.work_setup[0].model,model);
  assert.equal(validated.setup_segments[0].setup.model,model);
 }
 for(const model of ['gpt-5.5\n','model name','sk-'+'a'.repeat(32),'a'.repeat(101)]){
  const invalid=structuredClone(record);
  invalid.setup_segments[0].setup.model=model;
  assert.throws(()=>records.validate(invalid));
 }
 record.provenance.evaluator.model='future-model-v7.4-preview';
 assert.throws(()=>records.validate(record));
});

test('restricted reviewer accepts reports from the Claude chat, Cowork and Claude Code skill',()=>{
 const records=api();
 for(const surface of ['claude-chat','claude-cowork','claude-code']){
  const record=JSON.parse(execFileSync('python3',['-c',`import json,sys
from fbn.session_analysis.submission import build_submission
surface=sys.argv[1]
summary={'configuration':{'harness':{'name':surface,'provider':'anthropic'}}}
print(json.dumps(build_submission(summary,{'schema':'fbn-session-analytics-1','quality':{'processing_status':'complete'}},{'harness':surface,'model':'unknown','reasoning_effort':'unknown'},[])))`,surface],{encoding:'utf8'}));
  assert.equal(record.provenance.evaluator.harness,surface);
  assert.equal(record.work_setup[0].harness,surface);
  records.validate(record);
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

async function page(responses, feedback) {
 class Element{
  constructor(){this.children=[];this.value='';this.textContent='';this.disabled=false;this.checked=false;this.classList={toggle(){}};}
  append(...children){this.children.push(...children);}replaceChildren(...children){this.children=[...children];}
  setAttribute(){}reset(){}querySelector(){return null;}click(){downloads.push(this.download);}
  get options(){return this.children;}
 }
 const elements=new Map(),downloads=[],blobs=[],calls=[];
 const element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
 const root={querySelector:selector=>element(selector.match(/\[id="(.*)"\]/)[1]),querySelectorAll:()=>[]};
 const context={window:{addEventListener(){},scrollTo(){}},document:{createElement:()=>new Element()},sessionStorage:{getItem(){return '/previous-tab-folder';},setItem(){},removeItem(){}},confirm:()=>true,Map,Array,JSON,Error,Object,Number,RegExp,setTimeout:()=>{},URL:{createObjectURL(blob){blobs.push(blob);return 'blob:fictional';},revokeObjectURL(){}},Blob,FormData:class{get(key){return feedback[key]??null;}},
  fetch:async(path,options={})=>{
   calls.push({path,options});
   const handler=responses[path];
   if(!handler)throw Error('Unexpected request: '+path);
   return {ok:true,json:async()=>handler(options)};
  }};
 vm.createContext(context);vm.runInContext(source,context);await context.window.initBatchReview(root,'/api/batch-review');
 return {element,downloads,blobs,calls};
}

test('restricted file selection, review and download bypass legacy library, source matching and model requests',async()=>{
 const {element,downloads,blobs,calls}=await page({
  '/api/batch-review/config':()=>({token:'fictional'}),
  '/api/task-library/sessions':()=>({files:[]}),
  '/api/task-library/settings':()=>({start_blank:true}),
 },{will_use:'false',happy_with_work:'neutral',worked_score:'4'});
 const before=calls.length,record=fixture();
 record.timing.work_date='2026-11-05';
 record.timing.elapsed_minutes=15;
 Object.assign(record.work_setup[0],{model:'gpt-6.1-sol',reasoning_effort:'ultra'});
 const body=JSON.stringify(record);
 const input=element('single-file-input');
 input.onchange({target:{files:[{name:'PRIVATE_FILENAME.json',size:body.length,text:async()=>body}],value:'selected'}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(element('single-file-status').textContent,/Loaded 1 submission/);
 const facts=Object.fromEntries(element('session-facts').children.map(pair=>pair.children.map(child=>child.textContent)));
 assert.equal(facts['First work date (Shanghai)'],'Unavailable');
 assert.equal(facts['Last work date (Shanghai)'],'2026-11-05');
 assert.equal(facts['Model and reasoning'],'gpt-6.1-sol · ultra reasoning');
 assert.equal(element('session-analytics-available').disabled,true);
 assert.equal(element('session-analytics-choice').hidden,true);
 await element('review').onsubmit({preventDefault(){}});
 assert.match(element('status').textContent,/Automatic analysis was not rerun/);
 element('export').onclick();
 assert.equal(calls.length,before);assert.equal(downloads.length,1);
 const exported=JSON.parse(await blobs[0].text());
 assert.equal(exported.record_id,record.record_id);assert.equal(exported.revision,2);assert.equal(exported.human_feedback.happy_with_work,'neutral');
 assert.deepEqual(exported.timing,record.timing);
 assert.equal(JSON.stringify(exported).includes('PRIVATE_FILENAME'),false);
 assert.equal(Object.hasOwn(exported,'source_sha256'),false);
 assert.equal(Object.hasOwn(exported.human_feedback,'reviewed_at'),false);
});

test('preferred restricted folder opens with its saved classification, feedback, and in-place save',async()=>{
 const folder='/dated-summaries';
 const file='batch-session-001-example.json';
 const record=fixture();
 record.analytics.classification={...record.analytics.classification,primary_category:'coding',secondary_categories:['research','data'],difficulty:'complex',multiple_objectives:false};
 record.timing.work_turns=0;
 record.timing.work_start_date='2026-11-04';
 record.timing.work_date='2026-11-05';
 record.timing.elapsed_minutes=12.5;
 record.timing.first_token_ms=850;
 record.analytics.signals.explicit_acceptance_delay_minutes=18;
 record.human_feedback={source:'user_review',will_use:false,happy_with_work:'neutral',worked_score:4};
 const revised=api().feedback(record,{source:'user_review',will_use:null,happy_with_work:'positive',worked_score:null},record.revision);
 const {element,calls}=await page({
  '/api/batch-review/config':()=>({token:'fictional',default_folder:'/older-default',preferred_folder:folder}),
  '/api/task-library/sessions':()=>({folder:'/legacy-library',files:[]}),
  '/api/task-library/settings':()=>({default_folder:'',start_blank:false}),
  '/api/batch-review/open-folder':options=>{
   assert.equal(JSON.parse(options.body).folder,folder);
   return {batch_id:'example-batch',folder,files:[file],restricted_files:[file],restricted_feedback:{[file]:record.human_feedback},result:{reviews:{}}};
  },
  [`/api/batch-review/document/${file}?batch_id=example-batch`]:()=>({sha256:'original-source',document:record}),
  '/api/batch-review/review':options=>{
   assert.equal(options.headers['X-Review-Token'],'fictional');
   assert.deepEqual(JSON.parse(options.body),{batch_id:'example-batch',file,source_sha256:'original-source',will_use:null,happy_with_work:'positive',worked_score:null});
   return {sha256:'revised-source',document:revised};
  },
 },{will_use:'',happy_with_work:'positive',worked_score:''});
 const fields=id=>Object.fromEntries(element(id).children.map(pair=>pair.children.map(child=>child.textContent)));
 assert.equal(element('folder-input').value,folder);
 assert.equal(element('conversation-panel').hidden,true);
 assert.equal(element('legacy-details').hidden,true);
 assert.equal(element('submission-details').hidden,false);
 assert.equal(fields('session-facts')['Work turns'],'0');
 assert.equal(fields('session-facts')['First work date (Shanghai)'],'2026-11-04');
 assert.equal(fields('session-facts')['Last work date (Shanghai)'],'2026-11-05');
 assert.equal(fields('session-facts')['Elapsed time'],'12.5 minutes');
 assert.equal(fields('session-facts')['Time to first token'],'850 ms');
 assert.equal(fields('automatic-outcomes')['Time to explicit acceptance'],'18 minutes');
 assert.deepEqual(fields('automatic-classification'),{'Primary category':'Coding','Secondary categories':'Research, Data',Difficulty:'Complex','Multiple objectives':'No'});
 assert.equal(element('progresslabel').textContent,'1 of 1 reviewed');
 assert.match(element('status').textContent,/Saved human feedback loaded/);
 await element('review').onsubmit({preventDefault(){}});
 assert.equal(element('meta').textContent,`Submission · Revision ${revised.revision}`);
 assert.equal(element('status').textContent,'Feedback saved in this submission.');
 assert.equal(calls.some(({path})=>path.includes('/availability')||path.includes('/session-analysis/')),false);
});

 test('Antigravity and Gemini CLI remain distinct in overall setup and model segments',()=>{
 const records=api();
 for(const harness of ['antigravity','gemini-cli']){
  const record=fixture();record.work_setup[0].harness=harness;
  record.work_setup[0].model='gemini-3-pro';
  record.setup_segments=[{segment:1,setup:structuredClone(record.work_setup[0]),work_turns:1,usage:structuredClone(record.work_usage),status_counts:{completed:1,interrupted:0,incomplete:0,unknown:0}}];
  records.validate(record);
  assert.equal(record.work_setup[0].harness,harness);
  assert.equal(record.setup_segments[0].setup.harness,harness);
 }
});


test('Antigravity CLI evaluator provenance matches Python projection and retains restricted fields',()=>{
 const records=api();
 const record=JSON.parse(execFileSync('python3',['-c',`import json
from fbn.session_analysis.submission import build_submission
profile={'harness':'antigravity','transport':'antigravity-cli','model':'gemini-4-hydrogen','reasoning_effort':'medium'}
print(json.dumps(build_submission({}, {'schema':'fbn-session-analytics-1','quality':{'processing_status':'complete'}},profile,[{'reported_model':'gemini-4-hydrogen'}])))`],{encoding:'utf8'}));
 records.validate(record);
 assert.deepEqual(record.provenance.evaluator,{harness:'antigravity',transport:'antigravity-cli',model:'gemini-4-hydrogen',reasoning_effort:'medium',model_identity:'reported_match',reasoning_effort_source:'requested'});
 for(const [field,value] of [['model','gemini-future-private-model'],['transport','private-model-endpoint'],['harness','unrecognized-provider'],['reasoning_effort_source','inferred']]){
  const invalid=structuredClone(record);invalid.provenance.evaluator[field]=value;
  assert.throws(()=>records.validate(invalid));
 }
});
