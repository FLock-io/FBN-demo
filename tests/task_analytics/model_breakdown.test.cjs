const {test} = require('node:test');
const assert = require('node:assert/strict');
const {summarize} = require('../../web/task-analytics/model-breakdown.js');

function session(workSetup, primaryCategory, difficulty) {
  return {record: {
    work_setup: workSetup?.map(([model, reasoning_effort]) => ({model, reasoning_effort})),
    analytics: {classification: {primary_category: primaryCategory, secondary_categories: ['writing'], difficulty}},
    provenance: {evaluator: {model: 'gpt-6-luna'}},
  }};
}

test('counts sessions once for each work model and distinct effort, with overlap across models', () => {
  const summary = summarize([
    session([['gpt-6-sol', 'high'], ['gpt-6-sol', 'medium'], ['gpt-6-sol', 'medium'],
      ['gpt-6-astra', 'high']], 'coding', 'complex'),
    session([['gpt-6-sol', 'medium']], 'research', 'routine'),
  ]);

  assert.equal(summary.totalSessions, 2);
  assert.equal(summary.mixedModelSessions, 1);
  assert.deepEqual(summary.categories, ['coding', 'research']);
  assert.deepEqual(summary.difficulties, ['routine', 'complex', 'unknown']);
  assert.deepEqual(Object.keys(summary.models[0].reasoningCounts), ['medium', 'high']);
  assert.deepEqual(summary.models, [
    {model: 'gpt-6-sol', sessions: 2, categoryCounts: {coding: 1, research: 1},
      difficultyCounts: {routine: 1, complex: 1, unknown: 0}, reasoningCounts: {medium: 2, high: 1}},
    {model: 'gpt-6-astra', sessions: 1, categoryCounts: {coding: 1, research: 0},
      difficultyCounts: {routine: 0, complex: 1, unknown: 0}, reasoningCounts: {high: 1}},
  ]);
});

test('retains missing or unknown work setups separately from known models', () => {
  const summary = summarize([
    session([], undefined, undefined),
    session(undefined, 'unsupported', 'unsupported'),
    session([['gpt-6-sol', undefined], ['unknown', 'low']], 'writing', 'routine'),
    session([['gpt-6-astra', 'none']], 'coding', 'complex'),
  ]);

  assert.equal(summary.totalSessions, 4);
  assert.equal(summary.mixedModelSessions, 1);
  assert.deepEqual(summary.categories, ['coding', 'writing', 'unknown']);
  assert.deepEqual(summary.models.map(row => [row.model, row.sessions]), [
    ['unknown', 3], ['gpt-6-astra', 1], ['gpt-6-sol', 1],
  ]);
  assert.deepEqual(summary.models[0], {
    model: 'unknown', sessions: 3, categoryCounts: {coding: 0, writing: 1, unknown: 2},
    difficultyCounts: {routine: 1, complex: 0, unknown: 2}, reasoningCounts: {unknown: 2, low: 1},
  });
  assert.deepEqual(summary.models[1].reasoningCounts, {none: 1});
  assert.deepEqual(summary.models[2].reasoningCounts, {unknown: 1});
});

test('an empty batch has no models or category columns', () => {
  assert.deepEqual(summarize([]), {
    models: [], categories: [], difficulties: ['routine', 'complex', 'unknown'],
    totalSessions: 0, mixedModelSessions: 0,
  });
});
