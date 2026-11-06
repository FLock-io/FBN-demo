/* Count saved sessions by recorded work model and automatic classification. */
(() => {
  'use strict';

  const categories = ['coding', 'research', 'writing', 'data', 'operations', 'other', 'unknown'];
  const difficulties = ['routine', 'complex', 'unknown'];
  const reasoningLevels = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'unknown'];
  const knownLabel = (value, labels) => labels.includes(value) ? value : 'unknown';
  const reportedLabel = value => typeof value === 'string' && value.trim() ? value.trim() : 'unknown';

  function summarize(sessions) {
    const groups = new Map();
    const observedCategories = new Set();
    let mixedModelSessions = 0;

    for (const {record} of sessions) {
      const classification = record.analytics?.classification;
      const category = knownLabel(classification?.primary_category, categories);
      const difficulty = knownLabel(classification?.difficulty, difficulties);
      observedCategories.add(category);

      const sessionModels = new Map();
      for (const setup of record.work_setup || []) {
        const model = reportedLabel(setup.model);
        if (!sessionModels.has(model)) sessionModels.set(model, new Set());
        sessionModels.get(model).add(knownLabel(setup.reasoning_effort, reasoningLevels));
      }
      if (!sessionModels.size) sessionModels.set('unknown', new Set(['unknown']));
      if (sessionModels.size > 1) mixedModelSessions += 1;

      for (const [model, efforts] of sessionModels) {
        if (!groups.has(model)) {
          groups.set(model, {
            model, sessions: 0, categoryCounts: {}, difficultyCounts: {}, reasoningCounts: new Map(),
          });
        }
        const row = groups.get(model);
        row.sessions += 1;
        row.categoryCounts[category] = (row.categoryCounts[category] || 0) + 1;
        row.difficultyCounts[difficulty] = (row.difficultyCounts[difficulty] || 0) + 1;
        for (const effort of efforts) {
          row.reasoningCounts.set(effort, (row.reasoningCounts.get(effort) || 0) + 1);
        }
      }
    }

    const categoryColumns = categories.filter(category => observedCategories.has(category));
    const columns = (labels, counts) => Object.fromEntries(labels.map(label => [label, counts[label] || 0]));
    const models = [...groups.values()]
      .sort((a, b) => b.sessions - a.sessions || a.model.localeCompare(b.model))
      .map(row => ({
        model: row.model,
        sessions: row.sessions,
        categoryCounts: columns(categoryColumns, row.categoryCounts),
        difficultyCounts: columns(difficulties, row.difficultyCounts),
        reasoningCounts: Object.fromEntries(reasoningLevels.filter(level => row.reasoningCounts.has(level))
          .map(level => [level, row.reasoningCounts.get(level)])),
      }));

    return {
      models, categories: categoryColumns, difficulties: [...difficulties],
      totalSessions: sessions.length, mixedModelSessions,
    };
  }

  if (typeof module !== 'undefined' && module.exports) module.exports = {summarize};
  if (typeof window !== 'undefined') window.FBNModelBreakdown = {summarize};
})();
