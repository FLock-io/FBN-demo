/* Read the analysis embedded in the local restricted session submissions. */
(() => {
  'use strict';

  const responseSchema = 'fbn-dashboard-submissions-1';
  const outcomeNames = [
    ['acceptance', 'Acceptance'],
    ['satisfaction', 'Satisfaction'],
    ['task_success', 'Task success'],
  ];
  const escape = value => String(value).replace(/[&<>"']/g, character =>
    ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[character]));
  const readable = value => value.replaceAll('_', ' ').replace(/^./, first => first.toUpperCase());
  const numbers = new Intl.NumberFormat('en', {maximumFractionDigits: 2});

  function display(value, empty = 'Unavailable') {
    if (value == null) return empty;
    if (typeof value === 'boolean') return value ? 'Yes' : 'No';
    if (typeof value === 'number') return numbers.format(value);
    if (Array.isArray(value)) return value.length ? value.map(item => display(item)).join(', ') : 'None recorded';
    return readable(value);
  }

  function facts(entries) {
    return `<dl class="saved-facts">${entries.map(([name, value, empty]) =>
      `<div><dt>${escape(name)}</dt><dd>${escape(display(value, empty))}</dd></div>`).join('')}</dl>`;
  }

  function countLabels(records, select) {
    const counts = new Map();
    for (const record of records) {
      const key = select(record);
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    return [...counts].sort(([left, a], [right, b]) => b - a || left.localeCompare(right));
  }

  function breakdown(title, counts, total) {
    return `<article class="panel panel-pad"><h3>${title}</h3>${counts.map(([name, count]) =>
      `<div class="category-line"><span>${escape(display(name))}</span><div class="bar-track" aria-hidden="true"><span style="width:${100 * count / total}%"></span></div><strong>${count}</strong></div>`).join('')}</article>`;
  }

  function overview({folder, sessions, invalid_count}, frozen = false) {
    const records = sessions.map(item => item.record);
    const total = records.length;
    const metric = (label, count, detail) =>
      `<article class="metric"><span class="label">${label}</span><strong>${count}</strong><small>${detail}</small></article>`;
    const classification = record => record.analytics.classification;
    const difficulty = countLabels(records, record => classification(record).difficulty);
    const categories = countLabels(records, record => classification(record).primary_category);
    const multiple = records.filter(record => classification(record).multiple_objectives === true).length;
    const partial = records.filter(record => record.quality.source_coverage === 'partial').length;
    const reviewed = records.filter(record => record.human_feedback?.source === 'user_review').length;
    return `<section aria-labelledby="saved-overview-heading">
      <div class="hero">
        <div><p class="eyebrow">Saved session analysis</p><h1 id="saved-overview-heading">Explore saved analysis</h1>
          <p>Browse the automatic classifications, outcomes, and signals saved with each session.</p></div>
        <div class="run-status"><span class="status-pill">${frozen ? 'Frozen summaries' : 'Local folder'}</span><small>${escape(folder)}</small></div>
      </div>
      ${invalid_count > 0 ? `<p class="run-banner" role="status">Skipped ${escape(invalid_count)} invalid or unreadable ${invalid_count === 1 ? 'file' : 'files'}.</p>` : ''}
      <div class="metric-grid">
        ${metric('Saved sessions', total, 'Validated records')}
        ${metric('Multiple objectives', multiple, `of ${total} saved sessions`)}
        ${metric('Partial source coverage', partial, `of ${total} saved sessions`)}
        ${metric('User reviews', reviewed, `of ${total} saved sessions`)}
      </div>
      <div class="overview-grid">
        ${breakdown('Primary categories', categories, total)}
        ${breakdown('Difficulty', difficulty, total)}
      </div>
    </section>`;
  }

  function modelBreakdown({models, categories, difficulties, totalSessions, mixedModelSessions}) {
    const modelName = model => model === 'unknown' ? 'Unknown model' : escape(model);
    const effortName = effort => effort === 'xhigh' ? 'Extra high' : display(effort);
    const headers = labels => labels.map(label => `<th scope="col">${escape(display(label))}</th>`).join('');
    const cells = (labels, counts) => labels.map(label => `<td>${numbers.format(counts[label] || 0)}</td>`).join('');
    const modelRow = row => `<th scope="row">${modelName(row.model)}</th><td><strong>${numbers.format(row.sessions)}</strong></td>`;
    const reasoning = counts => Object.entries(counts).filter(([, count]) => count > 0).map(([effort, count]) =>
      `<span class="tag">${escape(effortName(effort))} ${numbers.format(count)}</span>`).join('');
    return `<section aria-labelledby="saved-models-heading">
      <div class="section-heading"><h2 id="saved-models-heading">Work models across sessions</h2>
        <p>${numbers.format(totalSessions)} saved sessions · ${numbers.format(mixedModelSessions)} listed under more than one model</p></div>
      <div class="panel saved-model-table"><div class="table-wrap">
        <table aria-label="Sessions, difficulty and reasoning by model">
          <caption>Session counts, difficulty and reasoning</caption>
          <thead><tr><th scope="col">Work model</th><th scope="col">Sessions</th>${headers(difficulties)}<th scope="col">Reasoning levels</th></tr></thead>
          <tbody>${models.map(row => `<tr>${modelRow(row)}${cells(difficulties, row.difficultyCounts)}
            <td><div class="saved-efforts">${reasoning(row.reasoningCounts)}</div></td></tr>`).join('')}</tbody>
        </table>
      </div>
      <p class="table-foot">Each session counts once per recorded work model. It can count under multiple reasoning levels for the same model. Unknown model covers work whose saved model label is unavailable.</p></div>
      <div class="panel saved-model-table"><div class="table-wrap">
        <table aria-label="Primary categories by work model">
          <caption>Primary categories by model</caption>
          <thead><tr><th scope="col">Work model</th><th scope="col">Sessions</th>${headers(categories)}</tr></thead>
          <tbody>${models.map(row => `<tr>${modelRow(row)}${cells(categories, row.categoryCounts)}</tr>`).join('')}</tbody>
        </table>
      </div>
      <p class="table-foot">Category and difficulty are automatic classifications of the whole session. Sessions using multiple models contribute to each relevant row.</p></div>
    </section>`;
  }

  function outcomes(saved) {
    return `<div class="assessment-grid">${outcomeNames.map(([key, title]) => {
      const claim = saved[key];
      return `<article class="assessment"><span>${title}</span><strong>${escape(display(claim.label))}</strong>
        ${facts([['Scope', claim.scope], ['Applies to latest result', claim.applies_to_latest_scope],
          ['Confidence', claim.confidence], ['Basis', claim.basis],
          ...(claim.unknown_reasons.length ? [['Reasons for uncertainty', claim.unknown_reasons]] : [])])}
        </article>`;
    }).join('')}</div>`;
  }

  function counts(label, entries) {
    return `<details class="evidence-toggle"><summary>${label}</summary>
      ${facts(Object.entries(entries).map(([key, value]) => [readable(key), value]))}</details>`;
  }

  function detail({label, record}) {
    const {classification, outcomes: savedOutcomes, signals} = record.analytics;
    const {quality, human_feedback: review} = record;
    return `<div class="detail-top"><p class="eyebrow">Saved session</p><h2>${escape(label)}</h2></div>
      <div class="detail-body">
        <h3>Automatic classification</h3>
        ${facts([
          ['Primary category', classification.primary_category], ['Secondary categories', classification.secondary_categories],
          ['Difficulty', classification.difficulty], ['Multiple objectives', classification.multiple_objectives],
        ])}
        <h3>Automatic outcomes</h3>
        <p>Unknown means the saved analysis did not establish an outcome. Human feedback appears below.</p>
        ${outcomes(savedOutcomes)}
        <h3>Interaction signals</h3>
        ${facts([
          ['Substantive follow-up messages', signals.substantive_followup_messages],
          ['Messages with unknown intent', signals.unknown_intent_messages],
          ['Observed correction messages (minimum)', signals.correction_message_lower_bound],
          ['Correction count complete for retained messages', signals.correction_count_complete_for_retained_messages],
          ['Acceptance after observed corrections', signals.acceptance_after_observed_corrections],
          ['Delay to explicit acceptance (minutes)', signals.explicit_acceptance_delay_minutes],
          ['Negative experience detected', signals.negative_experience_detected],
          ['Success reports', signals.success_report_events], ['Failure reports', signals.failure_report_events],
          ['Iteration requested', signals.iteration_ever_requested], ['Iteration state', signals.iteration_state],
          ['Iteration kinds', signals.iteration_kinds],
        ])}
        ${counts('Follow-up intent counts', signals.followup_intent_counts)}
        ${counts('Reaction counts', signals.reaction_counts)}
        <h3>Coverage and quality</h3>
        ${facts([
          ['Source coverage', quality.source_coverage], ['Analysis coverage', quality.analysis_coverage],
          ['Quote validation', quality.quote_validation], ['Tool coverage', quality.tool_coverage],
          ['Retained messages', quality.retained_message_count], ['Inspected messages', quality.inspected_message_count],
          ['Validated evidence items', quality.validated_evidence_count], ['Rejected evidence items', quality.rejected_evidence_count],
          ['Warnings', quality.warning_codes],
        ])}
        <details class="evidence-toggle"><summary>Additional quality counts</summary>
          ${facts([
            ['Downgraded claims', quality.downgraded_claim_count], ['Excluded messages', quality.excluded_message_count],
            ['Tool events', quality.tool_event_count], ['Inspected tool events', quality.inspected_tool_event_count],
            ['Omitted tool events', quality.omitted_tool_event_count], ['Attachment references', quality.attachment_reference_count],
          ])}</details>
        <h3>Saved human feedback</h3>
        ${facts([
          ['Would use the result', review?.will_use, 'Unanswered'],
          ['Satisfaction', review?.happy_with_work, 'Unanswered'],
          ['Worked score (out of 5)', review?.worked_score, 'Unanswered'],
        ])}
      </div>`;
  }

  function renderResults(root, data) {
    const models = window.FBNModelBreakdown.summarize(data.sessions);
    root.innerHTML = `${overview(data, window.FBN_RESTRICTED_SNAPSHOT)}${modelBreakdown(models)}
      <section aria-labelledby="saved-session-heading">
        <div class="section-heading"><h2 id="saved-session-heading">Session details</h2></div>
        <div class="saved-session-select"><label for="saved-session">Choose a session</label>
          <select id="saved-session">${data.sessions.map(({label, record}, index) =>
            `<option value="${index}">${escape(label)} · ${escape(display(record.analytics.classification.primary_category))}</option>`).join('')}</select></div>
        <div id="saved-session-detail" class="detail">${detail(data.sessions[0])}</div>
      </section>`;
    const output = root.querySelector('#saved-session-detail');
    root.querySelector('#saved-session').addEventListener('change', event => {
      const session = data.sessions[Number(event.currentTarget.value)];
      if (session) output.innerHTML = detail(session);
    });
  }

  function showState(root, title, message, role = 'status') {
    root.innerHTML = `<div class="result-state" role="${role}"><h2>${escape(title)}</h2><p>${escape(message)}</p></div>`;
  }

  async function loadSavedResults(root) {
    try {
      const response = await fetch('/api/dashboard/submissions', {cache: 'no-store'});
      if (!response.ok) throw Error('Request failed');
      const data = await response.json();
      if (data.schema !== responseSchema || !Array.isArray(data.sessions)) throw Error('Unsupported response');
      if (!data.available) {
        showState(root, 'Saved analysis folder unavailable', `The local workspace does not contain ${data.folder}.`);
      } else if (!data.sessions.length) {
        showState(root, 'No saved session analysis', `No valid session summaries were found in ${data.folder}.`);
      } else {
        renderResults(root, data);
      }
    } catch {
      const message = window.FBN_RESTRICTED_SNAPSHOT ? 'The frozen session summaries could not be loaded.' : 'Check that the local FBN server is running, then refresh this page.';
      showState(root, 'Could not load saved analysis', message, 'alert');
    }
  }

  if (typeof module !== 'undefined' && module.exports) module.exports = {detail, overview};
  if (typeof document === 'undefined') return;
  const root = document.getElementById('saved-results');
  if (!root) return;
  if (window.FBN_SNAPSHOT && !window.FBN_RESTRICTED_SNAPSHOT) {
    root.hidden = true;
    return;
  }
  if (!window.FBN_RESTRICTED_SNAPSHOT && (window.FBN_HOSTED || new URLSearchParams(location.search).get('mode') === 'synthetic')) {
    showState(root, 'Saved local analysis', 'Open the local FBN companion to view your saved session summaries.');
    return;
  }
  loadSavedResults(root);
})();
