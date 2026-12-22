const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const {
  configurationKey, aggregateRows, chooseConfigurations, taskStats, overlapNote, projectSubmissions,
} = require('../../web/dashboard/dashboard.js');

const activity = (model, effort, sessions, turns = 7) => ({
  model, reasoning_effort: effort, work_turns: turns, sessions,
});
const feedback = (model, effort, mean, answered = 1) => ({
  model, reasoning_effort: effort,
  worked_score: {mean, answered},
  session_summaries: answered, reviewed_session_summaries: answered,
  will_use: {yes: answered, answered},
  satisfaction: {positive: answered, neutral: 0, negative: 0},
});
function result(usage = [], reviews = [], days = 60) {
  return {activity: {windows: [{days, configurations: usage}]},
    feedback: {configurations: reviews}, sessions: []};
}
const find = (rows, model, effort) => rows.find(row => row.key === configurationKey(model, effort));

test('usage and feedback join by the full model and reasoning pair', () => {
  const input = result([
    activity('same-model', 'high', 100),
    activity('same-model', 'low', 20),
  ], [
    feedback('same-model', 'low', 5, 2),
    feedback('same-model', 'high', 1, 4),
  ]);
  const rows = aggregateRows(input);
  assert.equal(rows.length, 2);
  assert.equal(find(rows, 'same-model', 'high').usageScore, 100);
  assert.equal(find(rows, 'same-model', 'high').feedbackScore, 0);
  assert.equal(find(rows, 'same-model', 'high').aggregateScore, 50);
  assert.equal(find(rows, 'same-model', 'low').usageScore, 20);
  assert.equal(find(rows, 'same-model', 'low').feedbackScore, 100);
  assert.equal(find(rows, 'same-model', 'low').aggregateScore, 60);
  assert.equal(input.feedback.configurations[0].model, 'same-model');
  assert.equal(input.feedback.configurations[0].worked_score.mean, 5);
});

test('weighted scores follow the selected usage weight without changing source values', () => {
  const input = result([activity('a', 'high', 100), activity('b', 'low', 50)],
    [feedback('a', 'high', 1), feedback('b', 'low', 5)]);
  const rows = aggregateRows(input, 60, 20);
  assert.equal(find(rows, 'a', 'high').aggregateScore, 20);
  assert.equal(find(rows, 'b', 'low').aggregateScore, 90);
  assert.equal(find(rows, 'b', 'low').usageScore, 50);
  assert.equal(find(rows, 'b', 'low').feedbackScore, 100);
});

test('more work turns never raise a score', () => {
  const rows = aggregateRows(result([activity('quick', 'high', 10, 20), activity('chatty', 'high', 10, 400), activity('untimed', 'high', 5, null)],
    ['quick', 'chatty', 'untimed'].map(model => feedback(model, 'high', 4))));
  assert.deepEqual(rows.map(row => [row.model, row.usageScore, row.aggregateScore]),
    [['chatty', 100, 87.5], ['quick', 100, 87.5], ['untimed', 50, 62.5]]);
});

test('a missing source remains unavailable rather than becoming zero or being reweighted', () => {
  const noUsage = aggregateRows({activity: {windows: []},
    feedback: {configurations: [feedback('a', 'high', 4)]}, sessions: []});
  assert.equal(noUsage[0].usageScore, null);
  assert.equal(noUsage[0].feedbackScore, 75);
  assert.equal(noUsage[0].aggregateScore, null);
  const noFeedback = aggregateRows(result([activity('a', 'high', 10)]));
  assert.equal(noFeedback[0].usageScore, 100);
  assert.equal(noFeedback[0].feedbackScore, null);
  assert.equal(noFeedback[0].aggregateScore, null);
});

test('recorded zero activity and the minimum feedback score remain measured zero', () => {
  const rows = aggregateRows(result([
    activity('active', 'high', 10), activity('zero', 'low', 0, 0),
  ], [feedback('active', 'high', 5), feedback('zero', 'low', 1)]));
  const zero = find(rows, 'zero', 'low');
  assert.equal(zero.usage.sessions, 0);
  assert.equal(zero.usageScore, 0);
  assert.equal(zero.feedbackScore, 0);
  assert.equal(zero.aggregateScore, 0);
});

test('feedback without an answered rating cannot contribute an aggregate score', () => {
  const rows = aggregateRows(result([activity('a', 'high', 10)],
    [feedback('a', 'high', 5, 0)]));
  assert.equal(rows[0].feedbackScore, null);
  assert.equal(rows[0].aggregateScore, null);
});

test('the usage window changes the activity source while retaining the matching feedback', () => {
  const input = result([activity('a', 'high', 100), activity('b', 'low', 20)],
    [feedback('a', 'high', 5), feedback('b', 'low', 3)]);
  input.activity.windows.push({days: 7, configurations: [
    activity('a', 'high', 10), activity('b', 'low', 20),
  ]});
  const row = find(aggregateRows(input, 7), 'a', 'high');
  assert.equal(row.usage.sessions, 10);
  assert.equal(row.usageScore, 50);
  assert.equal(row.feedbackScore, 100);
  assert.equal(row.aggregateScore, 75);
});

test('comparison selection allows three distinct configurations and supports removal', () => {
  const original = ['a', 'b'];
  assert.deepEqual(chooseConfigurations(original, 'c', true), ['a', 'b', 'c']);
  assert.deepEqual(original, ['a', 'b']);
  assert.deepEqual(chooseConfigurations(['a', 'b', 'c'], 'd', true), ['a', 'b', 'c']);
  assert.deepEqual(chooseConfigurations(['a', 'b', 'c'], 'a', true), ['a', 'b', 'c']);
  assert.deepEqual(chooseConfigurations(['a', 'b', 'c'], 'b', false), ['a', 'c']);
  assert.deepEqual(chooseConfigurations([], 'a', false), []);
});

test('unknown outcomes remain in the task denominator and unknown corrections never qualify as low repair', () => {
  const task = (outcome, corrections) => ({feedback: {outcome, corrections}});
  const stats = taskStats([
    task('accepted', 0), task('accepted', 1), task('accepted', 2),
    task('accepted', null), task('unknown', 0), task('unsuccessful', 0), {},
  ]);
  assert.deepEqual(stats, {n: 7, known: 5, low: 2});
  assert.deepEqual(taskStats([]), {n: 0, known: 0, low: 0});
});

test('the shared evidence caveat explains overlapping configuration ratings', () => {
  assert.match(overlapNote, /Mixed-configuration session rows overlap/);
  assert.match(overlapNote, /session-level rating does not attribute the result to one model/);
});

test('classification comparison groups saved task types and complexity by exact configuration', () => {
  const {classificationRows} = require('../../web/dashboard/dashboard.js');
  const a = {key:configurationKey('a','high')}, b = {key:configurationKey('a','low')};
  const sessions = [
    {category:'coding',complexity:'complex',configurations:[{model:'a',reasoning:'high'},{model:'a',reasoning:'low'}],review:{worked_score:4}},
    {category:'coding',complexity:'routine',configurations:[{model:'a',reasoning:'high'}]},
    {category:'research',configurations:[{model:'a',reasoning:'low'}],review:{worked_score:5}},
    {category:'coding',complexity:'complex',configurations:[{model:'a',reasoning:'high'},{model:'a',reasoning:'high'}],review:{worked_score:2}},
  ];
  const groups = classificationRows(sessions,[a,b]);
  assert.deepEqual(groups.map(group=>[group.category,group.complexity]),[['coding','routine'],['coding','complex'],['research','unknown']]);
  assert.deepEqual(groups[1].cells,[{sessions:2,answered:2,mean:3},{sessions:1,answered:1,mean:4}]);
  assert.deepEqual(groups[0].cells,[{sessions:1,answered:0,mean:null},{sessions:0,answered:0,mean:null}]);
  assert.deepEqual(classificationRows([], [a]), []);
});

const setup = (model, reasoning_effort) => ({model, reasoning_effort});
function submission(label, review, turns, workSetup, segments) {
  return {label, record:{
    analytics:{classification:{primary_category:'coding', difficulty:'complex'}},
    human_feedback:review ? {source:'user_review', ...review} : null,
    timing:{work_turns:turns}, work_setup:workSetup,
    setup_segments:segments.map(([setup, work_turns]) => ({setup, work_turns})),
  }};
}
const alpha = setup('alpha', 'high'), beta = setup('beta', 'medium');
const batch = {
  schema:'fbn-dashboard-submissions-1', available:true, folder:'task-summary-2026-11-05', invalid_count:0,
  sessions:[
    submission('Example <one>', {will_use:false, happy_with_work:'neutral', worked_score:2}, 5,
      [alpha,beta,alpha], [[alpha,1], [alpha,2], [beta,2]]),
    submission('Example two', {will_use:true, happy_with_work:null, worked_score:5}, 3, [alpha], [[alpha,3]]),
    submission('Example three', null, null, [beta], [[beta,null]]),
  ],
};

test('submission feedback tracks each answer and counts a mixed session once per work configuration', () => {
  const projected = projectSubmissions(batch);
  const {overall, configurations} = projected.feedback;
  assert.deepEqual(overall.review_coverage, {numerator:2, denominator:3});
  assert.deepEqual(overall.will_use, {yes:1, no:1, answered:2});
  assert.deepEqual(overall.satisfaction, {positive:0, neutral:1, negative:0, answered:1});
  assert.deepEqual(overall.worked_score, {mean:3.5, answered:2});
  assert.equal(configurations[0].session_summaries, 2);
  assert.equal(configurations[1].reviewed_session_summaries, 1);
  assert.equal(projected.activity.cohort.work_turns, null);
  assert.equal(projected.activity.cohort.configurations[0].work_turns, 6);
  assert.equal(projected.activity.cohort.configurations[1].work_turns, null);
  assert.equal(find(aggregateRows(projected, 7), 'alpha', 'high').usageScore, 100);
});

const script = readFileSync(require.resolve('../../web/dashboard/dashboard.js'), 'utf8');
const legacy = {...result([activity('legacy', 'low', 15)], [feedback('legacy', 'low', 4)]),
  schema:'fbn-latest-session-analytics-1', available:true, sessions:[{category:'coding'}]};
async function openDashboard(search, sources, window = {}) {
  const elements = new Map(), calls = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, {closest:() => ({style:{}})});
    return elements.get(id);
  };
  const location = {search, pathname:'/observatory/index.html'};
  vm.runInNewContext(script, {
    URL, URLSearchParams, location, window,
    document:{getElementById:element, querySelector:element, querySelectorAll:() => []},
    fetch:async path => {
      calls.push(path);
      if (!sources[path]) throw Error('Unexpected request');
      return {ok:true, json:async () => sources[path]};
    },
  });
  await new Promise(resolve => setImmediate(resolve));
  return {calls, element, location};
}

test('the local dashboard compares November 5 feedback by configuration without a session feedback section', async () => {
  const {calls, element, location} = await openDashboard('?source=personal', {'/api/dashboard/submissions':batch});
  assert.deepEqual(calls, ['/api/dashboard/submissions']);
  const markup = element('app').innerHTML;
  assert.match(markup, /task-summary-2026-11-05/);
  assert.doesNotMatch(markup, /Your session feedback|See feedback by session/);
  const summary = element('dashboard-summary').innerHTML;
  assert.match(summary, /Matching user reviews/);
  assert.match(summary, /3\.5 <small>\/ 5<\/small>/);
  const comparison = element('comparison-table').innerHTML;
  assert.match(comparison, /Configuration feedback comparison/);
  assert.match(comparison, /Would use/);
  assert.match(comparison, /Positive \/ neutral \/ negative/);
  assert.match(comparison, /Worked as intended/);
  assert.doesNotMatch(markup, /Last 7 days/);
  const select = element('evidence-source');
  assert.equal(select.value, 'batch');
  select.value = 'actual';
  select.onchange();
  assert.equal(location.href, '/observatory/index.html?source=personal&mode=actual&cohort=saved');
});

test('the batch selector applies one session window to usage, feedback and the combined score', async () => {
  const indexed = {
    ...batch,
    sessions: batch.sessions.map(({label, record}, i) => ({label, record:{...record, record_id:String(i)}})),
    date_windows:{as_of:'2026-11-06', dated_record_ids:['0','1'], windows:{7:[], 14:['1'], 30:['0','1']}},
  };
  const {calls, element} = await openDashboard('?source=personal&cohort=saved',
    {'/api/dashboard/submissions':indexed}, {FBN_HOSTED:true, FBN_SNAPSHOT:true, FBN_RESTRICTED_SNAPSHOT:true});
  const select = element('usage-days');
  const summary = () => element('dashboard-summary').innerHTML;
  const comparison = () => element('comparison-table').innerHTML;
  const show = days => { select.value = String(days); select.onchange(); };

  assert.equal(select.value, '0');
  assert.match(element('app').innerHTML, /Last 7 days.*Last 14 days.*Last 30 days/);
  assert.match(element('batch-period-note').textContent, /Nov 6, 2026.*1 undated session/);
  assert.match(summary(), /3\.5 <small>\/ 5<\/small>/);
  show(14);
  assert.match(summary(), /Work turns · last 14 days<\/span><strong>3<\/strong>/);
  assert.match(summary(), /5 <small>\/ 5<\/small>/);
  assert.match(comparison(), /Aggregate \/ 100<\/td><td>100<\/td>/);
  assert.doesNotMatch(comparison(), /beta/);
  show(30);
  assert.match(summary(), /Work turns · last 30 days<\/span><strong>8<\/strong>/);
  assert.match(summary(), /3\.5 <small>\/ 5<\/small>/);
  assert.match(comparison(), /Aggregate \/ 100<\/td><td>81\.3<\/td>/);
  show(7);
  assert.match(element('experience-chart').innerHTML, /No dated sessions in this window/);
  assert.match(summary(), /Work turns · last 7 days<\/span><strong>0<\/strong>/);
  show(0);
  assert.match(summary(), /<strong>3<\/strong><small>3 analyzed/);
  assert.match(element('experience-chart').innerHTML, /beta/);
  assert.deepEqual(calls, ['/api/dashboard/submissions']);
});

test('saved analytics remains available when the batch is absent or explicitly deselected', async () => {
  const paths = {'/api/dashboard/submissions':{...batch, available:false, sessions:[]}, '/api/task-analytics/latest':legacy};
  const missing = await openDashboard('?source=personal', paths);
  assert.deepEqual(missing.calls, ['/api/dashboard/submissions','/api/task-analytics/latest']);
  assert.match(missing.element('app').innerHTML, /Last 7 days/);
  assert.doesNotMatch(missing.element('app').innerHTML, /Your session feedback/);
  const saved = await openDashboard('?source=personal&cohort=saved', paths);
  assert.deepEqual(saved.calls, ['/api/task-analytics/latest']);
  const select = saved.element('evidence-source');
  assert.equal(select.value, 'actual');
  select.value = 'batch';
  select.onchange();
  assert.equal(saved.location.href, '/observatory/index.html?source=personal&mode=actual');
  const snapshot = await openDashboard('?source=personal', paths, {FBN_SNAPSHOT:true});
  assert.deepEqual(snapshot.calls, ['/api/task-analytics/latest']);
  const demo = await openDashboard('?source=demo&mode=synthetic', paths);
  assert.deepEqual(demo.calls, []);
  assert.match(demo.element('app').innerHTML, /Illustrative example/);
});
