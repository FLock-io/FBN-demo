const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const {sortFeedback,activityRows,feedbackTable,activityTable,complexityBreakdown,overview} = require('../../web/task-analytics/analytics-results.js');

function group(model,mean,answered=1) {
  return {model,reasoning_effort:'medium',worked_score:{mean,answered},reviewed_session_summaries:answered,session_summaries:answered,will_use:{yes:answered,answered},satisfaction:{positive:answered,neutral:0,negative:0}};
}

test('feedback ranks by actual mean, answer count for ties, and missing answers last',() => {
  const input = [group('missing',null),group('low',2),group('tie-small',5,1),group('tie-large',5,4),group('middle',4)];
  assert.deepEqual(sortFeedback(input).map(row=>row.model),['tie-large','tie-small','middle','low','missing']);
  assert.equal(input[0].model,'missing');
  assert.match(feedbackTable({configurations:input}),/4 answers/);
});

test('activity ranks by 60-day work turns while preserving the 7/30/60 windows',() => {
  const activity = {windows:[
    {days:7,work_turns:20,distinct_sessions:2,configurations:[{model:'recent',reasoning_effort:'medium',work_turns:20,sessions:2}]},
    {days:30,work_turns:50,distinct_sessions:5,configurations:[{model:'recent',reasoning_effort:'medium',work_turns:20,sessions:2},{model:'older',reasoning_effort:'medium',work_turns:30,sessions:3}]},
    {days:60,work_turns:100,distinct_sessions:9,configurations:[{model:'recent',reasoning_effort:'medium',work_turns:20,sessions:2},{model:'older',reasoning_effort:'medium',work_turns:80,sessions:7}]},
  ]};
  assert.deepEqual(activityRows(activity).map(row=>row.model),['older','recent']);
  const html = activityTable(activity,12);
  assert.match(html,/80 \/ 7/);
  assert.match(html,/100 \/ 9/);
  assert.match(html,/All 12 selected sessions form the baseline/);
});

test('overview keeps user feedback distinct, escapes imported text, and places activity after feedback',() => {
  const result = {run:{selected:2,completed:2,evaluator:{model:'<img src=x onerror=alert(1)>',reasoning:'medium'}},sessions:[{},{}],indicators:{category_mix:{'<script>':2}},feedback:{overall:{review_coverage:{numerator:2,denominator:2}},configurations:[group('<script>alert(1)</script>',4)]},activity:{windows:[]}};
  const html = overview(result);
  assert.ok(html.indexOf('Your feedback by model') < html.indexOf('Model and reasoning activity</h2>'));
  assert.doesNotMatch(html,/<script>|<img/);
  assert.match(html,/&lt;img/);
  assert.match(html,/These are your recorded answers/);
  assert.doesNotMatch(html,/Outcome evidence coverage|Remaining dashboard gaps/);
});

test('task complexity shows all analyzed sessions and stays with conversation findings',() => {
  const html = overview({run:{selected:31,completed:31},sessions:[],indicators:{difficulty_mix:{routine:7,complex:18,unknown:6}}});
  assert.match(html,/<dt>Routine<\/dt><dd>7<span> \/ 31 sessions/);
  assert.match(html,/<dt>Complex<\/dt><dd>18<span> \/ 31 sessions/);
  assert.match(html,/<dt>Unknown<\/dt><dd>6<span> \/ 31 sessions/);
  assert.match(html,/Automatic classifications · not yet human reviewed/);
  assert.ok(html.indexOf('What the conversations show') < html.indexOf('Task complexity'));
  assert.ok(html.indexOf('Task complexity') < html.indexOf('Your feedback by model'));
});

test('missing or inconsistent complexity data stays unavailable while recorded zero is shown',() => {
  for (const mix of [undefined, {}, {routine:1,complex:2,unknown:3}, {routine:0,complex:0,unknown:null}]) {
    const html = complexityBreakdown(mix,3);
    assert.match(html,/Task complexity is unavailable/);
    assert.doesNotMatch(html,/<dt>Routine/);
  }
  const html = complexityBreakdown({routine:0,complex:3,unknown:0},3);
  assert.match(html,/<dt>Routine<\/dt><dd>0<span> \/ 3 sessions/);
  assert.match(html,/<dt>Unknown<\/dt><dd>0<span> \/ 3 sessions/);
  assert.doesNotMatch(html,/is unavailable/);
});

function missing() {
  return {schema:'fbn-latest-session-analytics-1',available:false,status:'missing',message:'No run exists',sessions:[]};
}
function saved() {
  return {schema:'fbn-latest-session-analytics-1',available:true,status:'completed',run:{selected:1,completed:1},
    sessions:[{id:'session-1',objective:'A saved objective',category:'coding',configurations:[],assessment:{},evidence:[],events:[]}],
    indicators:{category_mix:{coding:1}},feedback:{overall:{},configurations:[]},activity:{windows:[]}};
}
function harness(search='',responses=[missing()],{frozenPage=false,snapshot=false}={}) {
  const elements = new Map(), handlers = new Map(), timers=[];
  function el(id) {
    if(!elements.has(id)) elements.set(id,{id,open:false,value:'',hidden:false,innerHTML:'',textContent:'',
      classList:{toggle(){}},setAttribute(){},append(){},replaceChildren(){this.innerHTML='';},scrollIntoView(){this.scrolled=true;},
      addEventListener(name,fn){this['on'+name]=fn;},querySelector(selector){return el(selector);}});
    return elements.get(id);
  }
  const requests=[];
  const location={search,hash:'',href:'http://127.0.0.1:8784/'+search};
  const window={FBN_SNAPSHOT:snapshot,addEventListener(name,fn){handlers.set(name,fn);}};
  const document={getElementById:id=>id==='frozen-analytics'&&!frozenPage?null:el(id),createElement:()=>el('option')};
  const context={document,window,location,URL,URLSearchParams,Intl,Map,Set,Date,JSON,Number,String,Array,Promise,Error,
    setTimeout(fn){timers.push(fn);return timers.length;},clearTimeout(){},
    fetch:async url=>{requests.push(url);const response=responses.length>1?responses.shift():responses[0];if(response instanceof Error)throw response;return {ok:true,json:async()=>await response};}};
  vm.runInNewContext(fs.readFileSync('web/task-analytics/analytics-results.js','utf8'),context);
  return {elements,requests,handlers,timers};
}
async function flush(){await Promise.resolve();await Promise.resolve();await new Promise(resolve=>setTimeout(resolve,0));}

test('the current page reserves legacy analytics loading for frozen snapshots',async()=>{
  const local=harness('?configure=1',[saved()],{frozenPage:true});
  const frozen=harness('',[saved()],{frozenPage:true,snapshot:true});
  await flush();
  assert.deepEqual(local.requests,[]);
  assert.deepEqual(frozen.requests,['/api/task-analytics/latest']);
  assert.equal(frozen.elements.get('analysis-content').hidden,false);
  assert.equal(frozen.elements.get('[data-open-configuration]').hidden,true);
});

test('empty combined page opens configuration without substituting captured records',async()=>{
  const page=harness();await flush();
  assert.deepEqual(page.requests,['/api/task-analytics/latest']);
  assert.match(page.elements.get('analysis-status').innerHTML,/No saved analytics results yet|No run exists/);
  assert.equal(page.elements.get('analytics-configuration').open,true);
  assert.equal(page.elements.has('captured-workspace'),false);
  assert.equal(page.elements.has('show-captured'),false);
});

test('saved results are the default content and configuration remains collapsible',async()=>{
  const page=harness('',[saved()]);await flush();
  assert.equal(page.elements.get('analytics-configuration').open,false);
  assert.equal(page.elements.get('analysis-content').hidden,false);
  assert.match(page.elements.get('analysis-content').innerHTML,/Your work, in perspective/);
  page.elements.get('[data-open-configuration]').onclick();
  assert.equal(page.elements.get('analytics-configuration').open,true);
  assert.equal(page.elements.get('analytics-configuration').scrolled,true);
  page.elements.get('analytics-configuration').open=false;
  page.handlers.get('focus')();await flush();
  assert.equal(page.elements.get('analytics-configuration').open,false);
});

test('legacy configure query opens the panel but old captured links still render analytics',async()=>{
  const page=harness('?mode=actual&configure=1&task=task-123&result-view=captured',[saved()]);await flush();
  assert.equal(page.elements.get('analytics-configuration').open,true);
  assert.deepEqual(page.requests,['/api/task-analytics/latest']);
  assert.equal(page.elements.has('captured-workspace'),false);
});

test('an explicit configuration choice while results load is retained',async()=>{
  let resolve;const response=new Promise(done=>{resolve=done;});
  const page=harness('',[response]);
  const panel=page.elements.get('analytics-configuration');
  panel.onclick({target:{closest:()=>({})}});panel.open=false;
  resolve(missing());await flush();
  assert.equal(panel.open,false);
});

test('run or report completion automatically refreshes saved results without starting another operation',async()=>{
  const page=harness('',[missing(),saved()]);await flush();
  page.handlers.get('fbn:analytics-operation-complete')({detail:{operation:'report',status:'completed'}});await flush();
  assert.equal(page.elements.get('analysis-content').hidden,false);
  assert.deepEqual(page.requests,['/api/task-analytics/latest','/api/task-analytics/latest']);
});

test('a running analysis is followed until its saved result becomes available',async()=>{
  const page=harness('',[{...missing(),status:'running',message:'Analysis is running'},saved()]);await flush();
  assert.match(page.elements.get('analysis-status').innerHTML,/Session analytics is running/);
  assert.equal(page.timers.length,1);page.timers.shift()();await flush();
  assert.equal(page.elements.get('analysis-content').hidden,false);
});

test('synthetic mode does not request private saved analytics or offer a captured subpage',async()=>{
  const page=harness('?mode=synthetic');await flush();assert.deepEqual(page.requests,[]);
  assert.match(page.elements.get('analysis-status').innerHTML,/Synthetic mode does not access saved personal analysis/);
  assert.doesNotMatch(page.elements.get('analysis-status').innerHTML,/Captured usage/);
});

test('unavailable endpoint opens configuration and offers a retry without another dataset',async()=>{
  const page=harness('',[new Error('Offline')]);await flush();assert.equal(page.elements.get('analysis-content').hidden,true);
  assert.match(page.elements.get('analysis-status').innerHTML,/Offline/);assert.deepEqual(page.requests,['/api/task-analytics/latest']);
  assert.equal(page.elements.get('analytics-configuration').open,true);
});
