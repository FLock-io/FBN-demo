if (typeof location !== 'undefined' && location.pathname === '/plugin.html') location.replace('/batch-review/index.html' + location.search + location.hash);
/* Summary reader: selected file content stays in page memory; no network/storage calls. */
(() => {
  'use strict';
  const MAX_BYTES = 64 * 1024 * 1024;
  const schemas = new Set(['fbn-session-summary-1', 'fbn-task-summary-1', 'fbn-task-summary-0']);
  const object = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const array = value => Array.isArray(value) ? value : [];
  const text = value => typeof value === 'string' ? value : '';
  const number = value => typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
  const display = value => value === null || value === undefined || value === '' || value === 'unknown' ? 'Unknown'
    : typeof value === 'boolean' ? value ? 'Yes' : 'No'
    : typeof value === 'number' ? Number.isFinite(value) ? value.toLocaleString('en-US', {maximumFractionDigits: 2}) : 'Unknown'
    : typeof value === 'string' ? value : 'Unknown';

  function parseSummary(content) {
    let data;
    try { data = JSON.parse(content.replace(/^\uFEFF/, '')); }
    catch (_) { throw Error('This file is not valid JSON. Choose an exported summary JSON file, then try again.'); }
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw Error('A summary must be one JSON object, not a list or another value.');
    if (!schemas.has(data.schema)) throw Error('This is not a supported FBN summary. Choose fbn-session-summary-1 or fbn-task-summary-1 (older task-summary-0 also works).');
    const session = data.schema === 'fbn-session-summary-1';
    if (object(data.scope).type && object(data.scope).type !== (session ? 'session' : 'task')) throw Error('The summary schema and its scope disagree. Check the file before opening it.');
    const warnings = [];
    for (const group of [session ? 'session' : 'task', 'configuration', 'usage', 'nature', 'capture', 'feedback']) {
      if (!data[group] || typeof data[group] !== 'object' || Array.isArray(data[group])) warnings.push(`Missing or invalid ${group} section; its fields are shown as Unknown.`);
    }
    if (!text(data.summary_id)) warnings.push('No summary identity is recorded.');
    if (!Number.isInteger(data.revision) || data.revision < 0) warnings.push('No valid revision number is recorded.');
    const description = object(object(data.nature).description);
    if (!text(description.initial_request || description.objective)) warnings.push('No substantive initial request is recorded.');
    if (!Array.isArray(object(data.conversation).messages)) warnings.push('Detailed conversation is unavailable; this may be a redacted or older summary.');
    for (const [label, value] of [['resources', object(data.usage).resources], ['description', object(data.nature).description], ['resource coverage', object(data.usage).resource_coverage]]) {
      if (value != null && (typeof value !== 'object' || Array.isArray(value))) warnings.push(`Invalid ${label} section; unavailable fields are shown as Unknown.`);
    }
    const usage = object(data.usage), resources = object(usage.resources);
    for (const key of ['turns', 'tool_calls', 'user_followups']) {
      if (usage[key] != null && (typeof usage[key] !== 'number' || !Number.isFinite(usage[key]) || usage[key] < 0)) warnings.push(`Invalid ${key}; check the original record.`);
    }
    for (const key of ['total_tokens', 'input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens']) {
      if (resources[key] != null && (typeof resources[key] !== 'number' || !Number.isFinite(resources[key]) || resources[key] < 0)) warnings.push(`Invalid ${key}; check the original record.`);
    }
    return {data, session, warnings};
  }

  function renderSummary(doc, target, parsed, filename) {
    const {data, session, warnings} = parsed;
    const scope = object(data.scope), interval = object(data[session ? 'session' : 'task']);
    const capture = object(data.capture), reextraction = object(capture.reextraction);
    const config = object(data.configuration), usage = object(data.usage), resources = object(usage.resources);
    const coverage = object(usage.resource_coverage), conversation = object(data.conversation), nature = object(data.nature);
    const description = object(nature.description), feedback = object(data.feedback);
    const el = (tag, value, className) => {
      const node = doc.createElement(tag);
      if (value !== undefined) node.textContent = String(value);
      if (className) node.className = className;
      return node;
    };
    const append = (parent, ...children) => { for (const child of children) parent.appendChild(child); return parent; };
    const section = (parent, title) => {
      const node = el('section', undefined, 'summary-section'); append(node, el('h3', title)); parent.appendChild(node); return node;
    };
    const fields = (parent, rows) => {
      const dl = el('dl', undefined, 'summary-fields');
      for (const [label, value] of rows) append(dl, el('dt', label), el('dd', display(value)));
      parent.appendChild(dl);
    };
    const prose = (parent, value) => {
      const content = text(value);
      if (!content) { parent.appendChild(el('p', 'Unknown / not recorded.', 'reader-empty')); return; }
      const node = el('p', content.slice(0, 1200), 'summary-text'); parent.appendChild(node);
      if (content.length > 1200) {
        const more = el('button', 'Read more'); more.type = 'button';
        more.addEventListener('click', () => { node.textContent = content.slice(0, 100000); more.remove(); if (content.length > 100000) parent.appendChild(el('p', 'Display limited to 100,000 characters. The complete text remains in your original file.', 'summary-limit')); });
        parent.appendChild(more);
      }
    };
    const list = (parent, values, empty) => {
      const items = array(values).filter(v => typeof v === 'string');
      if (!items.length) { parent.appendChild(el('p', empty, 'reader-empty')); return; }
      const ol = el('ol');
      let shown = 0;
      const more = el('button', 'Show more'); more.type = 'button';
      const next = () => { for (const value of items.slice(shown, shown + 20)) { const li = el('li'); prose(li, value); ol.appendChild(li); } shown += 20; more.hidden = shown >= items.length; };
      more.addEventListener('click', next); append(parent, ol, more); next();
    };
    const table = (parent, headings, rows) => {
      if (!rows.length) { parent.appendChild(el('p', 'Not recorded.', 'reader-empty')); return; }
      const wrap = el('div', undefined, 'table-wrap'), tableNode = el('table'), head = el('thead'), tr = el('tr'), body = el('tbody');
      for (const heading of headings) { const th = el('th', heading); th.setAttribute('scope', 'col'); tr.appendChild(th); }
      head.appendChild(tr);
      for (const row of rows) { const r = el('tr'); for (const value of row) r.appendChild(el('td', display(value))); body.appendChild(r); }
      append(tableNode, head, body); wrap.appendChild(tableNode); parent.appendChild(wrap);
    };
    const details = (parent, title) => { const node = el('details'); node.appendChild(el('summary', title)); parent.appendChild(node); return node; };
    target.replaceChildren();
    const title = el('div', undefined, 'summary-title'), titleText = el('div');
    const heading = el('h2', session ? 'Session summary' : 'Task summary', 'reader-result-heading'); heading.tabIndex = -1;
    append(titleText, el('p', filename, 'summary-file-name'), heading, el('p', text(data.summary_id) || 'Identity unknown', 'mono'));
    const tags = el('div', undefined, 'summary-tags');
    append(tags, el('span', `Revision ${display(Number.isInteger(data.revision) ? number(data.revision) : null)}`, 'badge'), el('span', display(interval.final_status), interval.final_status === 'completed' ? 'badge observed' : 'badge'));
    if (session) tags.appendChild(el('span', 'Whole session', 'badge'));
    titleText.appendChild(tags); append(title, titleText, el('span', 'Read locally · not imported', 'badge observed')); target.appendChild(title);
    if (warnings.length) { const warning = el('details', undefined, 'reader-warning'); warning.open = true; append(warning, el('summary', `${warnings.length} field notice${warnings.length === 1 ? '' : 's'} — available evidence shown below`)); const ul = el('ul'); for (const item of warnings) ul.appendChild(el('li', item)); warning.appendChild(ul); target.appendChild(warning); }
    const metrics = el('div', undefined, 'summary-metrics');
    for (const [label, value] of [['Recorded tokens', resources.total_tokens], ['Work turns', usage.turns], ['Top-level tool calls', usage.tool_calls], ['Elapsed span (minutes)', interval.elapsed_minutes]]) {
      const card = el('article'); append(card, el('strong', display(number(value))), el('span', label)); metrics.appendChild(card);
    }
    target.appendChild(metrics);
    const request = section(target, session ? 'Initial request' : 'Task objective'); prose(request, description.initial_request ?? description.objective);
    request.appendChild(el('p', session ? `A session may contain several tasks. Task segmentation: ${display(scope.task_segmentation)}.` : 'One saved task range; reviewed boundaries and feedback are separate from extraction.', 'small muted'));
    const laterValues = description.subsequent_requests ?? description.requirements;
    const later = details(request, `Later requests / requirements (${Array.isArray(laterValues) ? laterValues.length : 'Unknown'})`);
    list(later, description.subsequent_requests ?? description.requirements, 'No later requests are recorded.');
    const outputs = section(target, 'Recorded account & outputs');
    if (description.work_summary) prose(outputs, description.work_summary);
    const recorded = details(outputs, 'Open recorded replies / outputs');
    list(recorded, description.recorded_outputs ?? description.outputs, 'Recorded reply text is unavailable.');
    if (Array.isArray(description.unresolved) && description.unresolved.length) { const pending = details(outputs, 'Recorded unresolved items'); list(pending, description.unresolved, 'Not recorded.'); }
    const grid = el('div', undefined, 'summary-grid'); target.appendChild(grid);
    const boundary = section(grid, 'Scope & source');
    fields(boundary, [['Schema', data.schema], ['Started', interval.started_at], ['Ended', interval.ended_at], ['Interval complete', interval.interval_complete], ['May contain multiple tasks', scope.may_contain_multiple_tasks], ['Boundary source', interval.boundary_source], ['Capture source', capture.source], ['Captured at', capture.captured_at], ['Parser', capture.parser_version], ['Extraction rules', conversation.classification_method ?? reextraction.method], ['Skill version', capture.skill_version]]);
    if (capture.reextraction) fields(boundary, [['Re-extracted from', reextraction.source], ['Prior revision', reextraction.input_revision], ['Original source refreshed', reextraction.original_source_refreshed], ['Original metadata coverage', reextraction.source_metadata_coverage]]);
    const resource = section(grid, 'Resources & coverage');
    fields(resource, [['Input tokens', number(resources.input_tokens)], ['Cached input tokens', number(resources.cached_input_tokens)], ['Output tokens', number(resources.output_tokens)], ['Reasoning output subset', number(resources.reasoning_output_tokens)], ['Resource coverage', coverage.status], ['Known turns', number(coverage.known_turns)], ['Selected turns', number(coverage.selected_turns)], ['Source coverage', object(capture.source_coverage).status], ['Conversation coverage', object(conversation.coverage).status], ['Conversation content policy', conversation.content_policy], ['Uncertain user records', number(object(conversation.coverage).uncertain_user_records)], ['Excluded context records', number(object(conversation.coverage).excluded_context_records)], ['Cost', number(usage.cost)]]);
    resource.appendChild(el('p', 'Cached input is included in input tokens. Reasoning output is a subset of output. Elapsed span includes idle gaps. Missing usage stays unknown; partial totals are lower bounds.', 'small muted'));
    const setup = section(target, 'Reported setup');
    const harness = object(config.harness);
    fields(setup, [['Configuration', config.config], ['Host', harness.host], ['Harness', harness.name], ['Runtime', harness.runtime], ['Reported provider', harness.provider], ['Configuration coverage', config.manifest_coverage]]);
    table(setup, ['Segment', 'Reported model', 'Effort', 'Turns', 'Tokens'], array(config.segments).filter(v => v && typeof v === 'object').slice(0, 500).map(segment => [segment.index, object(segment.configuration).model, object(segment.configuration).effort, segment.turns, object(segment.resources).total_tokens]));
    const ratings = section(target, 'Recorded feedback');
    ratings.appendChild(el('p', 'Shown exactly as recorded. Completion and follow-up counts do not establish acceptance or satisfaction.', 'small muted'));
    fields(ratings, [['Outcome', feedback.outcome], ['Acceptance', feedback.acceptance], ['Satisfaction', feedback.satisfaction], ['Experience (1–10)', feedback.experience_score], ['Corrections', feedback.corrections], ['Would reuse', feedback.reuse], ['Excluded', feedback.excluded], ['Feedback source', feedback.source]]);
    const messages = array(conversation.messages).filter(m => m && typeof m === 'object');
    const transcript = details(section(target, 'Conversation'), `Read retained messages (${Array.isArray(conversation.messages) ? messages.length : 'Unknown'})`);
    let messageCount = 0;
    const moreMessages = el('button', 'Show next 20 messages'); moreMessages.type = 'button';
    const messageList = el('div'); transcript.appendChild(messageList);
    const nextMessages = () => {
      for (const message of messages.slice(messageCount, messageCount + 20)) {
        const card = el('article', undefined, 'summary-message'); card.setAttribute('data-role', message.role === 'user' ? 'user' : 'assistant');
        append(card, el('strong', `${display(message.role)} · ${display(message.kind)}`), el('p', `${display(message.ref)} · turn ${display(message.turn)} · ${display(message.timestamp)}`, 'small muted'));
        prose(card, message.text);
        const provenance = object(message.extraction);
        if (message.extraction) card.appendChild(el('p', `Extraction: ${display(provenance.classification)} · origin: ${display(message.origin)}`, 'small muted'));
        messageList.appendChild(card);
      }
      messageCount += 20; moreMessages.hidden = messageCount >= messages.length;
    };
    moreMessages.addEventListener('click', nextMessages); transcript.appendChild(moreMessages); nextMessages();
    if (!messages.length) transcript.appendChild(el('p', 'Detailed conversation was not included in this file.', 'reader-empty'));
    const audit = details(section(target, 'Extraction & limitations'), `Inspect extraction decisions (${Array.isArray(conversation.extraction_records) ? conversation.extraction_records.length : 'Unknown'})`);
    table(audit, ['Message key', 'Turn', 'Classification', 'Decision rules'], array(conversation.extraction_records).slice(0, 500).map(raw => { const row = object(raw); return [row.message_key, row.turn, row.classification, [...new Set(array(row.segments).map(s => text(object(s).rule)).filter(Boolean))].join(', ')]; }));
    const limits = [...array(object(capture.source_coverage).limitations), ...array(object(conversation.coverage).limitations), ...array(data.not_available)];
    list(audit, limits, 'No additional limitation notes are recorded.');
    const tools = details(target, 'Observed tool names & counts');
    table(tools, ['Tool name', 'Top-level calls'], Object.entries(object(usage.tool_names)).slice(0, 500));
    target.hidden = false;
    return heading;
  }

  function installReader(doc, page) {
    const input = doc.querySelector('#summary-file'), drop = doc.querySelector('#summary-drop');
    const reset = doc.querySelector('#reader-reset'), result = doc.querySelector('#reader-result');
    const error = doc.querySelector('#reader-error'), status = doc.querySelector('#reader-status');
    const paste = doc.querySelector('#summary-paste'), pasteOpen = doc.querySelector('#reader-paste-open');
    if (!input || !drop || !reset || !result || !error || !status) return;
    let generation = 0;
    function clear(message = 'No file selected.') { generation++; input.value = ''; if (paste) paste.value = ''; result.replaceChildren(); result.hidden = true; error.hidden = true; error.textContent = ''; status.textContent = message; drop.classList.remove('dragging'); }
    async function openFiles(files) {
      const selected = Array.from(files || []);
      if (!selected.length) return;
      clear(); const ticket = generation;
      try {
        if (selected.length !== 1) throw Error('Choose one summary JSON at a time.');
        const file = selected[0];
        if (!/\.json$/i.test(file.name)) throw Error('Choose a .json summary file. Other file types cannot be read here.');
        if (file.size > MAX_BYTES) throw Error('This file is larger than 64 MB. Choose a smaller summary file.');
        status.textContent = `Reading ${file.name} locally…`;
        const content = await file.text();
        if (generation !== ticket) return;
        const parsed = parseSummary(content);
        const heading = renderSummary(doc, result, parsed, file.name);
        const pasteDetails = paste?.closest?.('details');
        if (pasteDetails) pasteDetails.open = false;
        status.textContent = `${file.name} opened locally. ${parsed.warnings.length ? `${parsed.warnings.length} field notice(s).` : 'No file content was uploaded.'}`;
        heading.focus();
      } catch (failure) {
        if (generation !== ticket) return;
        result.replaceChildren(); result.hidden = true;
        error.textContent = failure instanceof Error ? failure.message : 'The file could not be read. Choose it again or try another summary.';
        error.hidden = false; status.textContent = 'No summary is currently open.';
      } finally { if (generation === ticket) input.value = ''; }
    }
    input.addEventListener('change', event => { void openFiles(event.target.files); });
    if (paste && pasteOpen) pasteOpen.addEventListener('click', () => {
      const content = paste.value;
      void openFiles([{name: 'Pasted summary.json', size: new TextEncoder().encode(content).byteLength, text: async () => content}]);
    });
    reset.addEventListener('click', () => { clear('Reader cleared. Choose a file to begin again.'); input.focus(); });
    drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('dragging'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('dragging'));
    drop.addEventListener('drop', event => { event.preventDefault(); drop.classList.remove('dragging'); void openFiles(event.dataTransfer.files); });
    page.addEventListener('pagehide', () => clear());
    page.addEventListener('pageshow', event => { if (event.persisted) clear(); });
    return {openFiles, clear};
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = {parseSummary, renderSummary, installReader, display, MAX_BYTES};
  if (typeof document !== 'undefined') installReader(document, window);
})();
