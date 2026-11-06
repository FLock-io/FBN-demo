const test=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const {webcrypto,createHash}=require('node:crypto');
const script=fs.readFileSync('web/shared/snapshot.js','utf8');
function setup(corrupt=false, restricted=false) {
  const bytes=new TextEncoder().encode(JSON.stringify({schema:'fbn-session-summary-1',conversation:{messages:[{text:'Fictional evidence'}]}}));
  const hash=createHash('sha256').update(bytes).digest('hex'), calls=[];
  const entry={path:`summaries/${hash}.json`,sha256:corrupt?'b'.repeat(64):hash,source_sha256:'a'.repeat(64)};
  const window={fetch:async path=>{
    calls.push(path);
    if(path==='/snapshot/index.json')return new Response(JSON.stringify({files:['fictional.json'],reviews:{},documents:{'fictional.json':entry}}));
    if(path==='/snapshot/'+entry.path)return new Response(bytes);
    return new Response('{}');
  }};
  vm.runInNewContext(script,{window,location:{href:'https://example.test/',origin:'https://example.test',search:'',pathname:'/',hash:''},history:{replaceState(){}},document:{currentScript:{dataset:{restricted:String(restricted)}},addEventListener(){}},URL,URLSearchParams,Response,TextDecoder,Uint8Array,crypto:webcrypto});
  return {window,calls,entry};
}
test('API writes and unsupported reads never reach a server',async()=>{
  const {window,calls}=setup();
  for(const path of ['/api/task-library/reset','/api/task-library/availability','/api/batch-review/review','/api/refresh','/api/task-analytics/run','/api/demo'])assert.equal((await window.fetch(path,{method:'POST',body:'{}'})).status,405);
  assert.equal((await window.fetch('/api/task-library/settings')).status,405);
  assert.deepEqual(calls,[]);
  await window.fetch('/api/task-analytics/latest');await window.fetch('/api/observatory?mode=actual');
  assert.deepEqual(calls,['/snapshot/analytics.json','/snapshot/dashboard.json']);
});
test('individual summaries load on demand with verified bytes and original review identity',async()=>{
  const {window,calls,entry}=setup(),adapter=window.createSnapshotBatchReview();
  assert.equal(adapter.readOnly,true);await adapter.request('/api/open-folder');
  assert.deepEqual(calls,['/snapshot/index.json']);
  const loaded=await adapter.request('/api/document/fictional.json');
  assert.equal(loaded.sha256,'a'.repeat(64));assert.equal(loaded.shared_copy_modified,true);
  assert.equal(loaded.document.conversation.messages[0].text,'Fictional evidence');assert.equal(calls[1],'/snapshot/'+entry.path);
  await assert.rejects(adapter.request('/api/review'),/read-only/);await assert.rejects(adapter.request('/api/document/missing.json'),/not included/);
});
test('modified summary bytes are rejected',async()=>{
  const {window}=setup(true),adapter=window.createSnapshotBatchReview();await adapter.request('/api/open-folder');
  await assert.rejects(adapter.request('/api/document/fictional.json'),/hash does not match/);
});

test('restricted snapshots expose frozen submissions and omit legacy analytics routes', async () => {
  const {window,calls} = setup(false, true);
  assert.equal(window.FBN_RESTRICTED_SNAPSHOT, true);
  await window.fetch('/api/dashboard/submissions');
  assert.equal((await window.fetch('/api/dashboard/submissions', {method:'POST'})).status, 405);
  assert.equal((await window.fetch('/api/task-analytics/latest')).status, 405);
  const adapter = window.createSnapshotBatchReview();
  assert.equal(adapter.readOnly, true);
  assert.deepEqual((await adapter.request('/api/open-folder')).restricted_files, ['fictional.json']);
  assert.deepEqual(calls, ['/snapshot/submissions.json', '/snapshot/index.json']);
});
