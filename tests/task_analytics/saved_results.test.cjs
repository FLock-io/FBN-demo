const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const scriptPath = '../../web/task-analytics/saved-results.js';
const script = fs.readFileSync(require.resolve(scriptPath), 'utf8');
const modelScript = fs.readFileSync(require.resolve('../../web/task-analytics/model-breakdown.js'), 'utf8');

function session(label, category) {
  const claim = {
    label:'unknown', scope:'unclear', applies_to_latest_scope:false,
    confidence:'low', basis:'none', unknown_reasons:['no_feedback'],
  };
  return {label, record:{
    work_setup:[{model:'gpt-6-astra', reasoning_effort:'low'}],
    analytics:{
      classification:{primary_category:category, secondary_categories:['writing'], difficulty:'routine', multiple_objectives:false},
      outcomes:{acceptance:claim, satisfaction:claim, task_success:claim},
      signals:{correction_message_lower_bound:0, followup_intent_counts:{correction:0}, reaction_counts:{acceptance:null}},
    },
    quality:{source_coverage:'partial', warning_codes:[]},
    human_feedback:{source:'user_review', will_use:false, happy_with_work:null, worked_score:4},
  }};
}

function mount({data, search = '', hosted = false, snapshot = false, restricted = false}) {
  const select = {addEventListener(name, callback) { this[name] = callback; }};
  const detail = {innerHTML:''};
  const root = {
    innerHTML:'', hidden:false,
    querySelector(selector) { return selector === '#saved-session' ? select : detail; },
  };
  const requests = [];
  const context = vm.createContext({
    document:{getElementById:() => root},
    window:{FBN_HOSTED:hosted, FBN_SNAPSHOT:snapshot, FBN_RESTRICTED_SNAPSHOT:restricted},
    location:{search}, URLSearchParams,
    fetch:async (path, options) => {
      requests.push({path, method:options.method || 'GET'});
      return {ok:true, json:async () => data};
    },
  });
  vm.runInContext(modelScript, context);
  vm.runInContext(script, context);
  return {root, requests, select, detail};
}

test('the personal page reads saved submissions once and changes session without another request', async () => {
  const second = session('Second session', 'research');
  second.record.work_setup.push({model:'gpt-6.1-sol', reasoning_effort:'high'});
  const page = mount({data:{
    schema:'fbn-dashboard-submissions-1', available:true, folder:'task-summary-example', invalid_count:1,
    sessions:[session('<img src=x>', 'coding'), second],
  }});
  await new Promise(setImmediate);
  assert.deepEqual(page.requests, [{path:'/api/dashboard/submissions', method:'GET'}]);
  assert.match(page.root.innerHTML, /Primary categories/);
  assert.match(page.root.innerHTML, /2 saved sessions · 1 listed under more than one model/);
  assert.match(page.root.innerHTML, /<caption>Primary categories by model<\/caption>/);
  assert.match(page.root.innerHTML, /<th scope="row">gpt-6-astra<\/th><td><strong>2<\/strong><\/td><td>2<\/td><td>0<\/td><td>0<\/td>/);
  assert.match(page.root.innerHTML, /<span class="tag">High 1<\/span>/);
  assert.match(page.root.innerHTML, /Skipped 1 invalid or unreadable file/);
  assert.match(page.root.innerHTML, /&lt;img src=x&gt;/);
  assert.doesNotMatch(page.root.innerHTML, /<img|Run analytics|Configure next run/);
  page.select.change({currentTarget:{value:'1'}});
  assert.match(page.detail.innerHTML, /Second session/);
  assert.match(page.detail.innerHTML, /<dt>Primary category<\/dt><dd>Research<\/dd>/);
  assert.match(page.detail.innerHTML, /<dt>Applies to latest result<\/dt><dd>No<\/dd>/);
  assert.match(page.detail.innerHTML, /<dt>Observed correction messages \(minimum\)<\/dt><dd>0<\/dd>/);
  assert.match(page.detail.innerHTML, /Saved human feedback/);
  assert.match(page.detail.innerHTML, /<dt>Satisfaction<\/dt><dd>Unanswered<\/dd>/);
  assert.equal(page.requests.length, 1);
});

test('missing data reports its own state without substituting older analysis', async () => {
  const page = mount({data:{schema:'fbn-dashboard-submissions-1', available:false, folder:'task-summary-example', sessions:[]}});
  await new Promise(setImmediate);
  assert.match(page.root.innerHTML, /Saved analysis folder unavailable/);
  assert.equal(page.requests.length, 1);
});

test('the restricted snapshot renders embedded outcomes and feedback from a single request', async () => {
  const item = session('Session 001', 'coding');
  item.record.analytics.outcomes.task_success = {
    label:'succeeded', scope:'whole_session', applies_to_latest_scope:true,
    confidence:'high', basis:'recorded_check', unknown_reasons:[],
  };
  const page = mount({hosted:true, snapshot:true, restricted:true, data:{
    schema:'fbn-dashboard-submissions-1', available:true, folder:'Selected summaries', sessions:[item],
  }});
  await new Promise(setImmediate);
  assert.deepEqual(page.requests, [{path:'/api/dashboard/submissions', method:'GET'}]);
  assert.match(page.root.innerHTML, /Frozen summaries/);
  assert.match(page.root.innerHTML, /Task success<\/span><strong>Succeeded<\/strong>/);
  assert.match(page.root.innerHTML, /<dt>Worked score \(out of 5\)<\/dt><dd>4<\/dd>/);
});

test('hosted, synthetic and frozen views never request local submissions', () => {
  for (const options of [{hosted:true}, {search:'?mode=synthetic'}]) {
    const page = mount(options);
    assert.match(page.root.innerHTML, /Open the local FBN companion/);
    assert.deepEqual(page.requests, []);
  }
  const snapshot = mount({snapshot:true, hosted:true});
  assert.equal(snapshot.root.hidden, true);
  assert.deepEqual(snapshot.requests, []);
});
