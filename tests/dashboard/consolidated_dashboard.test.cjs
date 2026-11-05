const {test} = require('node:test');
const assert = require('node:assert/strict');
const {
  configurationKey, aggregateRows, chooseConfigurations, taskStats, overlapNote,
} = require('../../web/dashboard/dashboard.js');

const activity = (model, effort, turns, sessions = 1) => ({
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
  assert.equal(zero.usage.work_turns, 0);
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
  assert.equal(row.usage.work_turns, 10);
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
