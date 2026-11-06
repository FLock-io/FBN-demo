"use strict";
(() => {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const words = value => String(value ?? 'unknown').replaceAll('_', ' ');
  const numeric = value => typeof value === 'number' && Number.isFinite(value);
  const label = value => words(value).replace(/^./, c => c.toUpperCase());
  const fixed = value => numeric(value) ? value.toFixed(2) : 'Unavailable';
  const date = value => {
    const parsed = value ? new Date(value) : null;
    return parsed && !Number.isNaN(parsed.getTime()) ? parsed.toLocaleDateString('en-GB', {timeZone:'Asia/Shanghai',day:'numeric',month:'short',year:'numeric'}) : 'Date unavailable';
  };
  const fullDate = value => {
    const parsed = value ? new Date(value) : null;
    return parsed && !Number.isNaN(parsed.getTime()) ? parsed.toLocaleString('en-GB', {timeZone:'Asia/Shanghai',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}) : 'Date unavailable';
  };
  const scoreValue = row => numeric(row?.worked_score?.mean) ? row.worked_score.mean : -Infinity;
  const nameOrder = (a,b) => `${a.model} ${a.reasoning_effort}`.localeCompare(`${b.model} ${b.reasoning_effort}`);
  function sortFeedback(rows) {
    return [...rows].sort((a,b) => scoreValue(b)-scoreValue(a) || (b.worked_score?.answered || 0)-(a.worked_score?.answered || 0) || nameOrder(a,b));
  }
  function activityRows(activity) {
    const windows = new Map((activity?.windows || []).map(window => [window.days, window]));
    const pairs = new Map();
    for (const window of windows.values()) for (const item of window.configurations || []) {
      const key = JSON.stringify([item.model,item.reasoning_effort]);
      if (!pairs.has(key)) pairs.set(key, {model:item.model,reasoning_effort:item.reasoning_effort,windows:{}});
      pairs.get(key).windows[window.days] = item;
    }
    return [...pairs.values()].sort((a,b) => (b.windows[60]?.work_turns || 0)-(a.windows[60]?.work_turns || 0) || (b.windows[60]?.sessions || 0)-(a.windows[60]?.sessions || 0) || (b.windows[30]?.work_turns || 0)-(a.windows[30]?.work_turns || 0) || nameOrder(a,b));
  }
  const modelCell = row => `<strong>${escape(row.model || 'unknown')}</strong><small>${escape(row.reasoning_effort || 'unknown')} reasoning</small>`;
  function feedbackTable(feedback) {
    const rows = sortFeedback(feedback?.configurations || []);
    return `<div class="panel"><div class="table-wrap"><table aria-label="Feedback ranked by worked score"><thead><tr><th>Work model</th><th>Reviewed / selected</th><th>Will use / answered</th><th>Experience<br>positive / neutral / negative</th><th>Worked score ↓</th></tr></thead><tbody>${rows.map(row => `<tr><td>${modelCell(row)}</td><td>${escape(row.reviewed_session_summaries)} / ${escape(row.session_summaries)}</td><td>${escape(row.will_use?.yes)} / ${escape(row.will_use?.answered)}</td><td><span class="positive">${escape(row.satisfaction?.positive)}</span> / ${escape(row.satisfaction?.neutral)} / <span class="negative">${escape(row.satisfaction?.negative)}</span></td><td><strong>${fixed(row.worked_score?.mean)}</strong><small>out of 5 · ${escape(row.worked_score?.answered || 0)} answers</small></td></tr>`).join('') || '<tr><td colspan="5">No saved user reviews are available for these inputs.</td></tr>'}</tbody></table></div><div class="table-foot">Ranked by worked score, highest first. Ties use answer count, then model and reasoning name; missing scores appear last. These are your recorded answers for the original work. Sessions using multiple combinations appear in each relevant row; rows overlap. A session-level rating does not attribute the result to one model.</div></div>`;
  }
  function activityTable(activity, selected) {
    const windows = new Map((activity?.windows || []).map(window => [window.days,window]));
    const rows = activityRows(activity);
    return `<div class="panel"><div class="table-wrap"><table aria-label="Model and reasoning activity ranked by last 60 days work turns"><thead><tr><th>Work model</th><th>Last 7 days</th><th>Last 30 days</th><th>Last 60 days ↓</th></tr></thead><tbody>${rows.map(row => `<tr><td>${modelCell(row)}</td>${[7,30,60].map(days => `<td>${escape(row.windows[days]?.work_turns ?? 0)} / ${escape(row.windows[days]?.sessions ?? 0)}</td>`).join('')}</tr>`).join('')}<tr><td><strong>Total turns / distinct sessions</strong></td>${[7,30,60].map(days => `<td><strong>${escape(windows.get(days)?.work_turns ?? 'Unavailable')} / ${escape(windows.get(days)?.distinct_sessions ?? 'Unavailable')}</strong></td>`).join('')}</tr></tbody></table></div><div class="table-foot">Each cell shows work turns / distinct sessions. A work turn is one recorded assistant work cycle. Ranked by 60-day work turns; ties use 60-day sessions, then 30-day work turns, then model and reasoning name. Mixed sessions appear in each relevant row, so row session counts overlap. All ${escape(selected)} selected sessions form the baseline. Rolling windows end at ${escape(activity?.as_of || 'an unavailable date')} (${escape(activity?.timezone || 'timezone unavailable')}).</div></div>`;
  }
  function complexityBreakdown(difficulty, completed) {
    const groups = [['routine', 'Routine'], ['complex', 'Complex'], ['unknown', 'Unknown']];
    const available = Number.isInteger(completed) && completed >= 0 && groups.every(([key]) => Number.isInteger(difficulty?.[key]) && difficulty[key] >= 0) && groups.reduce((sum, [key]) => sum + difficulty[key], 0) === completed;
    return `<section class="panel complexity-breakdown" aria-labelledby="complexity-heading"><div class="complexity-heading"><h3 id="complexity-heading">Task complexity</h3><p>Automatic classifications · not yet human reviewed</p></div>${available ? `<dl class="complexity-grid">${groups.map(([key, name]) => `<div class="complexity-item"><dt>${name}</dt><dd>${escape(difficulty[key])}<span> / ${escape(completed)} sessions</span></dd></div>`).join('')}</dl><p class="note">All ${escape(completed)} analyzed sessions are included. Unknown means the retained conversation does not establish the difficulty.</p>` : '<p class="note">Task complexity is unavailable for this saved run.</p>'}</section>`;
  }
  function overview(result) {
    const run = result.run || {}, indicators = result.indicators || {}, feedback = result.feedback || {}, overall = feedback.overall || {};
    const selected = run.selected ?? result.sessions.length, completed = run.completed ?? result.sessions.length;
    const use = overall.will_use || {}, satisfaction = overall.satisfaction || {}, score = overall.worked_score || {}, coverage = overall.review_coverage || {};
    const categories = Object.entries(indicators.category_mix || {}).sort((a,b) => b[1]-a[1]);
    const maxCategory = Math.max(1,...categories.map(([,count]) => count));
    const signals = [
      ['Sessions requesting iteration', indicators.iteration_requested, 'A request to change, refine, or extend the work.'],
      ['Sessions with observed corrections', indicators.sessions_with_observed_corrections, 'The conversation contains a correction to earlier work.'],
      ['Earlier or scoped acceptance', indicators.sessions_with_scoped_acceptance_signals, 'An acceptance signal tied to a particular result or version.'],
      ['Explicit negative process feedback', indicators.negative_experience_detected, 'A recorded appraisal of the assistance or process.'],
    ];
    return `${result.stale || result.status === 'partial' ? `<div class="run-banner" role="status">${escape(result.message || 'Saved analysis needs attention.')} ${result.stale ? (typeof window !== 'undefined' && window.FBN_SNAPSHOT ? 'This snapshot preserves saved results that were stale at export. Updating them requires a new local analysis, export and deployment.' : 'These results may not reflect the current selection or latest run. Run analytics to refresh them.') : ''}</div>` : ''}
      <section id="analysis-overview"><div class="hero"><div><p class="eyebrow">From the full picture to each conversation</p><h1>Your work, in perspective.</h1><p>An overview of ${escape(completed)} analyzed sessions, with your feedback alongside the conversation evidence. Select a session below to see what happened in context.</p></div><div class="run-status"><span class="status-pill"><span class="dot"></span>${escape(completed)} of ${escape(selected)} sessions complete</span><small>Saved analysis · ${escape(date(run.finished_at))}<br>Evaluator: ${escape(run.evaluator?.model || 'unknown')} · ${escape(run.evaluator?.reasoning || 'unknown')}</small><div class="result-actions"><button type="button" data-refresh-analysis>Refresh results</button><button type="button" data-open-configuration>Configure next run</button></div></div></div>
      <div class="metric-grid"><article class="metric featured"><span class="label">Sessions analyzed</span><strong>${escape(completed)} <span>/ ${escape(selected)}</span></strong><small>${escape(run.failed || 0)} failed · ${escape(run.deferred || 0)} deferred</small></article><article class="metric"><span class="label">Would use the result</span><strong>${escape(use.yes ?? 0)} <span>/ ${escape(use.answered ?? 0)}</span></strong><small>${numeric(use.yes_fraction) ? Math.round(use.yes_fraction*100)+'% of your recorded answers' : 'No recorded answers'}</small></article><article class="metric"><span class="label">Positive experience</span><strong>${escape(satisfaction.positive ?? 0)} <span>/ ${escape(satisfaction.answered ?? 0)}</span></strong><small>${escape(satisfaction.neutral ?? 0)} neutral · ${escape(satisfaction.negative ?? 0)} negative</small></article><article class="metric"><span class="label">Worked as intended</span><strong>${fixed(score.mean)} <span>/ 5</span></strong><small>Average user rating · ${escape(score.answered ?? 0)} answers</small></article></div>
      <div class="overview-grid"><article class="panel panel-pad"><h3>What you worked on</h3>${categories.map(([category,count]) => `<div class="category-line"><span>${escape(label(category))}</span><div class="bar-track"><span style="width:${Math.max(0,100*count/maxCategory)}%"></span></div><strong>${escape(count)}</strong></div>`).join('')}</article><article class="panel panel-pad"><h3>Activity across the selected sessions</h3><div class="windows">${(result.activity?.windows || []).map(window => `<div class="window"><span>Last ${escape(window.days)} days</span><strong>${escape(window.distinct_sessions)} <small>sessions</small></strong><p>${escape(window.work_turns)} work turns</p></div>`).join('')}</div><p class="note">All ${escape(selected)} sessions form the baseline. Each window counts sessions with work in that period, so the totals differ. ${escape(result.activity?.coverage?.dated_turns ?? 'Unavailable')} recorded work turns have dates.</p></article></div>
      <div class="section-heading"><h2>What the conversations show</h2><p>Automatic interpretations · evidence stays available in each session</p></div><div class="signal-grid">${signals.map(([title,count,note]) => `<article class="signal"><div class="signal-count">${escape(count?.numerator ?? 0)}<span>/${escape(count?.denominator ?? completed)}</span></div><h3>${escape(title)}</h3><p>${escape(note)}</p></article>`).join('')}</div>
      ${complexityBreakdown(indicators.difficulty_mix, completed)}
      <div class="section-heading"><h2>Your feedback by model &amp; reasoning</h2><p>${escape(coverage.numerator ?? 0)} of ${escape(coverage.denominator ?? selected)} sessions have matching saved reviews</p></div><div class="review-caption"><span><i class="legend-dot"></i>${escape(satisfaction.positive ?? 0)} positive</span><span><i class="legend-dot neutral"></i>${escape(satisfaction.neutral ?? 0)} neutral</span><span><i class="legend-dot negative"></i>${escape(satisfaction.negative ?? 0)} negative</span></div>${feedbackTable(feedback)}
      <div class="section-heading"><h2>Model and reasoning activity</h2><p>Ranked by last 60 days’ work turns · highest first</p></div>${activityTable(result.activity,selected)}</section>`;
  }
  const internals = {escape,sortFeedback,activityRows,feedbackTable,activityTable,complexityBreakdown,overview};
  if (typeof module !== 'undefined' && module.exports) module.exports = internals;
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id);
  const frozen = $('frozen-analytics');
  if (frozen && (!window.FBN_SNAPSHOT || window.FBN_RESTRICTED_SNAPSHOT)) return;
  if (frozen) frozen.hidden = false;
  const state = $('analysis-status'), content = $('analysis-content');
  if (!state || !content) return;
  const configuration = $('analytics-configuration');
  let latest = null, selected = null, loading = false;
  let configurationChosen = false, configurationInitialized = false, refreshRequested = false, latestTimer = null;
  const query = new URLSearchParams(location.search);
  const requestedConfiguration = query.get('configure') === '1' || location.hash === '#analytics-configuration';
  function openConfiguration(scroll = false) {
    if (!configuration || window.FBN_SNAPSHOT) return;
    configuration.open = true;
    configurationChosen = true;
    if (scroll) configuration.scrollIntoView?.({behavior:'smooth',block:'start'});
  }
  function initialConfiguration(hasResults) {
    if (configurationInitialized) return;
    configurationInitialized = true;
    if (configuration && !configurationChosen) configuration.open = requestedConfiguration || !hasResults;
  }
  configuration?.addEventListener('click', event => {
    if (event.target.closest?.('summary')) configurationChosen = true;
  });
  if (requestedConfiguration) openConfiguration();
  function sessionMarkup() {
    return `<section id="analysis-sessions"><div class="section-heading"><h2>Explore the sessions</h2><p>Choose a conversation to read its objective, your review, and the evidence behind the analysis.</p></div><div class="session-toolbar"><label class="search"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="10" cy="10" r="6" stroke="currentColor" stroke-width="1.5"/><path d="m15 15 5 5" stroke="currentColor" stroke-width="1.5"/></svg><input id="analysis-search" type="search" aria-label="Search analyzed sessions" placeholder="Search objectives, models, or evidence…"></label><select id="analysis-category" aria-label="Filter sessions by category"><option value="">All work categories</option></select><select id="analysis-review-filter" aria-label="Filter by user review"><option value="">All user reviews</option><option value="yes">Would use</option><option value="no">Would not use</option><option value="negative">Negative experience</option></select></div><div class="session-layout"><aside class="session-sidebar" aria-label="Analyzed sessions"><div class="list-heading">Analyzed sessions<span id="analysis-list-count"></span></div><div id="analysis-session-list" class="session-list"></div></aside><div id="analysis-session-detail" class="detail"></div></div></section>`;
  }
  const configurations = session => (session.configurations || []).map(config => `${config.model} · ${config.reasoning}`).join(' / ');
  function renderList() {
    const query = $('analysis-search').value.trim().toLocaleLowerCase(), category = $('analysis-category').value, review = $('analysis-review-filter').value;
    const sessions = latest.sessions;
    const matches = sessions.filter(session => (!category || session.category === category) && (!review || review === 'yes' && session.review?.will_use === true || review === 'no' && session.review?.will_use === false || review === 'negative' && session.review?.happy_with_work === 'negative') && (!query || [session.objective,session.explanation,configurations(session),...(session.evidence || []).map(e => e.quote)].join(' ').toLocaleLowerCase().includes(query)));
    $('analysis-list-count').textContent = `${matches.length} of ${sessions.length}`;
    if (!matches.length) {
      $('analysis-session-list').innerHTML = '<div class="empty">No sessions match these filters.</div>';
      $('analysis-session-detail').innerHTML = '<div class="panel panel-pad empty">Try another search or clear the filters.</div>';
      return;
    }
    if (!matches.some(session => session.id === selected)) selected = matches[0].id;
    $('analysis-session-list').innerHTML = matches.map(session => `<button class="session-item" data-analysis-session="${escape(session.id)}" aria-current="${session.id === selected}"><div class="item-category">${escape(words(session.category))}</div><div class="item-title">${escape(session.objective)}</div><div class="item-meta">${escape(date(session.started))} · ${escape(session.turns ?? 'Unknown')} turns<br>${escape(configurations(session))}</div></button>`).join('');
    renderDetail();
  }
  function quote(evidence) {
    return `<blockquote class="quote">${escape(evidence.quote)}</blockquote><div class="source-label">${escape(words(evidence.role || 'recorded message'))} · ${escape(fullDate(evidence.timestamp))} · Exact quote${evidence.verbatim_validated ? ' verified' : ''}</div>`;
  }
  function renderDetail() {
    const session = latest.sessions.find(item => item.id === selected);
    if (!session) return;
    const review = session.review, evidence = new Map((session.evidence || []).map(item => [item.id,item]));
    const complexity = ['routine', 'complex'].includes(session.complexity) ? session.complexity : 'unknown';
    const classifications = `<article class="assessment"><span>Task type</span><strong>${escape(label(session.category || 'unknown'))}</strong><p>${escape(session.taskType || 'No task type description recorded.')}</p></article><article class="assessment"><span>Task complexity</span><strong>${escape(label(complexity))}</strong><p>${complexity === 'unknown' ? 'The saved analysis does not establish task complexity.' : 'Automatically classified from the retained conversation.'}</p></article>`;
    const reviewBox = review ? `<div class="review-box"><div class="box-label">Your saved review</div><div class="review-values"><div><span>Would use the result</span><strong>${review.will_use === true ? 'Yes' : review.will_use === false ? 'No' : 'Unavailable'}</strong></div><div><span>Experience</span><strong>${escape(label(review.happy_with_work || 'Unavailable'))}</strong></div><div><span>Worked as intended</span><strong>${escape(review.worked_score ?? '—')} / 5</strong></div></div><div class="review-date">Saved ${escape(fullDate(review.reviewed_at))} · Matches this exact summary version</div></div>` : '<div class="review-box">No matching user review is available.</div>';
    const events = (session.events || []).map(event => `<div class="event"><div class="event-date">${escape(fullDate(event.timestamp))}</div><div class="event-tags">${[...new Set([...(event.event_types || []),...(event.intents || [])])].map(tag => `<span class="tag">${escape(words(tag))}</span>`).join('')}</div>${(event.evidence_ids || []).map(id => evidence.get(id)).filter(Boolean).map(quote).join('')}</div>`).join('');
    $('analysis-session-detail').innerHTML = `<div class="detail-top"><p class="eyebrow">${escape(words(session.category))} · Analyzed session</p><h2>${escape(session.objective)}</h2><div class="detail-meta"><span>${escape(date(session.started))}</span><span>${escape(session.turns ?? 'Unknown')} recorded turns</span>${(session.configurations || []).map(config => `<span>${escape(config.model)} · ${escape(config.reasoning)}</span>`).join('')}${session.multipleObjectives ? '<span>Multiple objectives</span>' : ''}</div></div><div class="detail-body"><h3>What this session was about</h3><p>${escape(session.explanation || session.taskType || session.objective)}</p>${reviewBox}<h3>Automatic classification</h3><div class="assessment-grid">${classifications}</div><p class="detail-label-note">Task type and complexity are automatic classifications from the saved analysis and have not been human reviewed.</p><h3>How the conversation progressed</h3>${events || '<p>No follow-up reaction events were identified in the retained conversation.</p>'}<details class="evidence-toggle"><summary>View all ${(session.evidence || []).length} verified evidence quotes</summary>${(session.evidence || []).map(quote).join('')}</details><div class="session-id">Session ${escape(session.id)} · Summary revision ${escape(session.revision)}</div></div>`;
  }
  function renderResult(result) {
    const search = $('analysis-search')?.value || '', category = $('analysis-category')?.value || '', review = $('analysis-review-filter')?.value || '';
    latest = result;
    content.innerHTML = overview(result) + sessionMarkup();
    content.hidden = false;
    state.hidden = true;
    for (const item of [...new Set(result.sessions.map(session => session.category))].sort()) {
      const option = document.createElement('option'); option.value = item; option.textContent = label(item); $('analysis-category').append(option);
    }
    $('analysis-search').value = search; $('analysis-category').value = category; $('analysis-review-filter').value = review;
    for (const id of ['analysis-search','analysis-category','analysis-review-filter']) $(id).addEventListener(id === 'analysis-search' ? 'input' : 'change', renderList);
    $('analysis-session-list').addEventListener('click',event => {const row = event.target.closest('[data-analysis-session]'); if (!row) return; selected = row.dataset.analysisSession; renderList();});
    content.querySelector('[data-refresh-analysis]').onclick = () => loadLatest();
    content.querySelector('[data-open-configuration]').onclick = () => openConfiguration(true);
    if (window.FBN_SNAPSHOT) {
      content.querySelector('[data-open-configuration]').hidden = true;
      content.querySelector('[data-refresh-analysis]').hidden = true;
    }
    initialConfiguration(true);
    renderList();
  }
  function showState(title, message) {
    latest = null; selected = null; content.replaceChildren(); content.hidden = true; state.hidden = false;
    state.innerHTML = `<h2>${escape(title)}</h2><p>${escape(message)}</p><div class="result-actions"><button type="button" id="open-analysis-configuration">Configure analysis</button><button type="button" id="retry-analysis">Refresh results</button></div>`;
    $('retry-analysis').onclick = () => loadLatest();
    $('open-analysis-configuration').onclick = () => openConfiguration(true);
    if (window.FBN_SNAPSHOT) $('open-analysis-configuration').hidden = true;
    initialConfiguration(false);
  }
  async function loadLatest() {
    if (loading) { refreshRequested = true; return; }
    if (latestTimer) { clearTimeout(latestTimer); latestTimer = null; }
    if (new URLSearchParams(location.search).get('mode') === 'synthetic') {
      showState('Session analytics uses your selected summaries', 'Select actual session summaries on the task-summary page to prepare an analysis. Synthetic mode does not access saved personal analysis.');
      return;
    }
    loading = true;
    try {
      const response = await fetch('/api/task-analytics/latest', {headers:{Accept:'application/json'},cache:'no-store'});
      if (!response.ok) throw Error('Saved session analytics is unavailable from this server. Open this page in the updated local companion.');
      const result = await response.json();
      if (result.schema !== 'fbn-latest-session-analytics-1' || !Array.isArray(result.sessions)) throw Error('The saved analytics response could not be read. Refresh it or run analytics again.');
      if (!result.available || !result.sessions.length) {
        const title = result.status === 'running' ? 'Session analytics is running' : result.status === 'interrupted' ? 'The previous analysis was interrupted' : 'No saved analytics results yet';
        showState(title, result.message || 'Make sessions available on the task-summary page, then run task analytics.');
      } else renderResult(result);
      if (!window.FBN_SNAPSHOT && result.status === 'running') latestTimer = setTimeout(loadLatest, 3000);
    } catch (error) {
      showState('Saved session analytics is unavailable', error.message || 'Could not load the saved analysis.');
    } finally {
      loading = false;
      if (refreshRequested) { refreshRequested = false; loadLatest(); }
    }
  }
  window.addEventListener('focus', () => loadLatest());
  window.addEventListener('fbn:analytics-operation-started', event => {
    if (event.detail?.operation === 'run') loadLatest();
  });
  window.addEventListener('fbn:analytics-operation-complete', event => {
    if (['run','report','clear'].includes(event.detail?.operation)) loadLatest();
  });
  loadLatest();
})();
