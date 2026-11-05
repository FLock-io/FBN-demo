"use strict";
(() => {
  const $ = id => document.getElementById(id);
  if (!$('analytics-form')) return;
  if (window.FBN_SNAPSHOT) { $('analytics-configuration').hidden = true; return; }
  const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
  let jobId = null;
  let pollTimer = null;
  let busy = false;
  let currentOperation = null;
  let serviceConfig = null;
  let libraryInputDir = '';
  let analyticsOutputDir = '';
  let libraryCount = null;
  let configLoaded = false;
  let configPromise = null;
  const configuration = $('analytics-configuration');
  const editedFields = new Set();
  for (const id of ['model', 'reasoning', 'provider', 'tool-excerpts']) {
    for (const event of ['input', 'change']) $(id).addEventListener(event, () => editedFields.add(id));
  }

  function operationEvent(name, operation, data) {
    if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function' && typeof CustomEvent === 'function') {
      window.dispatchEvent(new CustomEvent(name, {detail:{operation,status:data?.status,jobId:data?.job_id || jobId}}));
    }
  }

  function error(message) { $('analytics-error').hidden = false; $('analytics-error').textContent = message; }
  function notice(message) { $('analytics-notice').textContent = message; }
  function clearError() { $('analytics-error').hidden = true; $('analytics-error').textContent = ''; }
  function value(id) { return $(id).value.trim(); }
  function pathFrom(data, keys) {
    for (const key of keys) {
      const candidate = key.split('.').reduce((current, part) => current && current[part], data);
      if (typeof candidate === 'string' && candidate.trim()) return candidate.trim();
    }
    return '';
  }
  function numberFrom(data, keys) {
    for (const key of keys) {
      const candidate = key.split('.').reduce((current, part) => current && current[part], data);
      if (Array.isArray(candidate)) return candidate.length;
      if (candidate !== undefined && candidate !== null && candidate !== '' && Number.isFinite(Number(candidate))) return Number(candidate);
    }
    return null;
  }
  function updateLibrary(data) {
    serviceConfig = data || {};
    const library = data?.summary_library || data?.session_library || data?.library || {};
    const hasLibraryMetadata = Object.keys(library).length > 0 || Boolean(data?.library_input_dir || data?.summary_library_dir || data?.analytics_input_dir);
    // Do not silently reuse the previous arbitrary input directory. The task
    // analytics page is tied to the summary library managed by tab 01.
    libraryInputDir = hasLibraryMetadata ? (pathFrom(data, ['library_input_dir', 'summary_library_dir', 'analytics_input_dir']) || pathFrom(library, ['input_dir', 'path', 'directory'])) : '';
    analyticsOutputDir = hasLibraryMetadata ? (pathFrom(data, ['analytics_output_dir']) || pathFrom(library, ['analytics_output_dir', 'output_dir'])) : '';
    libraryCount = numberFrom(data, ['library_count', 'summary_count', 'session_count', 'library.count', 'library.sessions', 'library.files', 'summary_library.count', 'summary_library.sessions', 'summary_library.files', 'session_library.count', 'session_library.sessions', 'session_library.files']);
    if (data?.library_stale !== undefined) library.stale = data.library_stale;
    const status = $('library-status');
    if (!status) return;
    if (!hasLibraryMetadata || !libraryInputDir) status.textContent = 'Session analytics storage is unavailable. Refresh 01 - task summary and try again.';
    else if (libraryCount === 0) status.textContent = 'No sessions available. Select sessions for analytics on 01 - task summary.';
    else if (libraryCount !== null) status.textContent = `${libraryCount} session${libraryCount === 1 ? '' : 's'} available for the next run${library.stale || library.changed_since_analysis ? '; analytics is stale' : ''}.`;
    else status.textContent = 'Sessions are available for analytics. Refresh before running to include the latest selection.';
    const feedbackStatus = $('reviewed-feedback-status');
    if (feedbackStatus) {
      const reviewed = numberFrom(data, ['reviewed_feedback_count']);
      const stale = numberFrom(data, ['reviewed_feedback_stale_count']) || 0;
      feedbackStatus.textContent = reviewed === null ? '' : `${reviewed} of ${libraryCount === null ? 'the selected' : libraryCount} sessions have matching user feedback${stale ? `; ${stale} outdated reviews excluded` : ''}.`;
    }
    status.dataset.count = libraryCount === null ? '' : String(libraryCount);
    status.dataset.stale = library.stale || library.changed_since_analysis ? 'true' : 'false';
    updateControls();
  }
  function setFormFromConfig(data) {
    const model = data?.model;
    if (model && typeof model === 'string' && !editedFields.has('model')) $('model').value = model;
    const reasoning = Array.isArray(data?.reasoning_options) ? data.reasoning_options : data?.reasoning;
    if (typeof reasoning === 'string' && !editedFields.has('reasoning')) $('reasoning').value = reasoning;
    const provider = data?.provider;
    if (typeof provider === 'string' && !editedFields.has('provider')) $('provider').value = provider;
    if (data?.tool_excerpts != null && !editedFields.has('tool-excerpts')) $('tool-excerpts').value = data.tool_excerpts;
  }
  function loadConfig({applyForm = !configLoaded} = {}) {
    if (configPromise) return configPromise;
    configPromise = (async () => {
      try {
        const data = await api('/api/task-analytics/config');
        if (applyForm) setFormFromConfig(data);
        configLoaded = true;
        updateLibrary(data);
        return data;
      } finally {
        configPromise = null;
        updateControls();
      }
    })();
    updateControls();
    return configPromise;
  }
  function config() {
    return {input_dir: libraryInputDir, output_dir: analyticsOutputDir, use_library: true, model: value('model'), reasoning: value('reasoning'), provider: value('provider'), tool_excerpts: Number(value('tool-excerpts') || 0)};
  }
  function updateControls() {
    const loading = Boolean(configPromise);
    $('analytics-form').setAttribute('aria-busy', String(busy || loading));
    $('refresh-library').disabled = busy || loading || !local;
    for (const id of ['run', 'clear-analytics']) $(id).disabled = busy || loading || !local || !configLoaded;
    if (libraryCount === 0 || !libraryInputDir) {
      $('run').disabled = true;
    }
  }
  function setBusy(next) {
    busy = next;
    updateControls();
  }
  function initializeConfig() {
    if (configLoaded || configPromise) return configPromise;
    notice('Loading analysis configuration…');
    return loadConfig().then(data => {
      setStatus(data, 'not_started');
      notice('');
    }).catch(e => {
      setStatus({status: 'unavailable', message: e.message});
      notice('The local analytics service is unavailable. Use Refresh available sessions to try again.');
    });
  }
  function setStatus(data, fallback) {
    const status = String(data?.status || fallback || 'unknown');
    const title = data?.title || (status === 'not_started' ? 'Ready for the next operation' : status === 'running' ? 'Analytics running' : status === 'completed' ? 'Analytics complete' : status === 'partial' ? 'Analytics complete with gaps' : status === 'failed' ? 'Analytics failed' : 'Analytics status');
    $('status-heading').textContent = title;
    $('status-badge').textContent = status === 'not_started' ? 'ready' : status.replaceAll('_', ' ');
    $('status-badge').className = `badge ${status}`;
    $('status-message').textContent = data?.message || data?.error || (status === 'not_started' ? 'No operation has been started on this page.' : 'No additional status message.');
    const progress = data?.completed == null || data?.total == null ? null : [Number(data.completed), Number(data.total)];
    $('status-progress').hidden = !progress;
    if (progress) { $('status-progress').max = Math.max(progress[1], 1); $('status-progress').value = Math.min(progress[0], progress[1]); }
    const details = data?.details || data?.summary || {};
    $('status-details').replaceChildren();
    for (const [key, v] of Object.entries(details).filter(([, value]) => value !== undefined && value !== null)) {
      const term = document.createElement('dt');
      term.textContent = key.replaceAll('_', ' ');
      const description = document.createElement('dd');
      description.textContent = typeof v === 'object' ? JSON.stringify(v) : String(v);
      $('status-details').append(term, description);
    }
    const links = [];
    for (const [key, label] of [['report_url', 'Open HTML report'], ['report_md_url', 'Open Markdown report'], ['output_url', 'Open preview JSON']]) if (data?.[key]) links.push([data[key], label]);
    $('report-links').replaceChildren();
    for (const [href, label] of links) {
      const link = document.createElement('a');
      link.className = 'button'; link.href = href; link.textContent = label;
      if (!href.startsWith('#')) { link.target = '_blank'; link.rel = 'noopener'; }
      $('report-links').append(link);
    }
    $('report-links').hidden = !links.length;
    $('status-output').hidden = !data?.output;
    if (data?.output) $('status-output').textContent = typeof data.output === 'string' ? data.output : JSON.stringify(data.output, null, 2);
  }
  async function api(path, options = {}) {
    const response = await fetch(path, {headers: {'Content-Type': 'application/json'}, ...options});
    let data = {};
    try { data = await response.json(); } catch (_) { /* server may return an empty response */ }
    if (!response.ok) throw Error(data.error || `Analytics request failed (${response.status}).`);
    return data;
  }
  function stopPolling() { if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; } }
  function completedNotice(operation, data) {
    if (data.status === 'failed') return `${operation} failed. Check the error below and adjust the inputs.`;
    if (data.status === 'partial') return operation === 'run' ? 'Run completed with partial coverage. Review the failure and deferred counts.' : `${operation} completed with gaps. Review the reported errors or baseline status.`;
    if (data.status !== 'completed') return `${operation} is ${data.status || 'in progress'}.`;
    if (operation === 'prepare') return 'Preview completed without a model or network request.';
    if (operation === 'run') return data.status === 'partial' || data.result?.failed || data.result?.deferred ? 'Run completed with partial coverage. Review the failure and deferred counts.' : 'Run completed across the available sessions. Updated analytics results are shown below.';
    if (operation === 'report') return 'Report regeneration completed. Updated analytics results are shown below.';
    return 'Saved analysis validation completed. Review the reported errors or baseline status.';
  }
  async function poll() {
    if (!jobId) return;
    try {
      const data = await api(`/api/task-analytics/status?job_id=${encodeURIComponent(jobId)}`);
      setStatus(data);
      if (['running', 'queued', 'pending'].includes(data.status)) pollTimer = setTimeout(poll, 1000);
      else {
        jobId = data.job_id || jobId;
        try { await loadConfig({applyForm: false}); } catch (_) { /* keep the completed job visible if the library refresh is unavailable */ }
        setBusy(false);
        notice(completedNotice(currentOperation, data));
        operationEvent('fbn:analytics-operation-complete', currentOperation, data);
      }
    } catch (e) { setStatus({status: 'failed', error: e.message}); setBusy(false); notice(completedNotice(currentOperation, {status: 'failed'})); }
  }
  async function action(kind) {
    if (busy || !local) return;
    clearError(); setBusy(true); stopPolling(); currentOperation = kind; notice(kind === 'run' ? `Starting the selected provider run across ${libraryCount === null ? 'stored' : libraryCount} sessions…` : `${kind === 'prepare' ? 'Preparing a local preview from stored sessions' : `Starting ${kind}`}…`);
    try {
      await loadConfig();
      if (['prepare', 'run'].includes(kind)) {
        if (!libraryInputDir) throw Error('The stored session library is not available. Refresh the task-summary page first.');
        if (libraryCount === 0) throw Error('No session summaries are available. Select sessions for analytics on the task-summary page first.');
      }
      const data = await api(`/api/task-analytics/${kind}`, {method: 'POST', body: JSON.stringify(config())});
      jobId = data.job_id || data.id || null; setStatus(data, 'completed');
      operationEvent('fbn:analytics-operation-started', kind, data);
      if (jobId && ['running', 'queued', 'pending'].includes(data.status)) poll();
      else {
        setBusy(false); notice(completedNotice(kind, data));
        operationEvent('fbn:analytics-operation-complete', kind, data);
      }
    } catch (e) { setStatus({status: 'failed', error: e.message}); error(e.message); setBusy(false); notice(completedNotice(kind, {status: 'failed'})); }
  }
  $('refresh-library').onclick = async () => {
    if (busy || !local) return;
    clearError(); setBusy(true); notice('Refreshing sessions available for analytics…');
    const initializing = !configLoaded;
    try { const data = await loadConfig({applyForm: initializing}); if (initializing) setStatus(data, 'not_started'); notice(libraryCount === 0 ? 'No sessions are available for analytics.' : `Found ${libraryCount === null ? 'the stored' : libraryCount} session${libraryCount === 1 ? '' : 's'} for analytics.`); }
    catch (e) { error(e.message); notice('The stored session library could not be refreshed.'); }
    finally { setBusy(false); }
  };
  $('clear-analytics').onclick = async () => {
    if (busy || !local) return;
    if (!window.confirm('Clear all saved analytics runs, reports and run history? Session summaries and reviews will be kept. This cannot be undone.')) return;
    clearError(); setBusy(true); stopPolling();
    notice('Clearing saved analytics data…');
    try {
      const data = await api('/api/task-analytics/clear', {method: 'POST', body: '{}'});
      jobId = null;
      setStatus(data);
      operationEvent('fbn:analytics-operation-complete', 'clear', data);
      await loadConfig({applyForm: false});
      notice('Analytics data cleared. Session summaries and reviews were kept.');
    } catch (e) { error(e.message); notice('Analytics data could not be cleared.'); }
    finally { setBusy(false); }
  };
  $('analytics-form').onsubmit = event => { event.preventDefault(); action('run'); };
  if (!local) {
    setStatus({status: 'unavailable', message: 'Task analytics runs only in the local companion. The hosted demo does not access personal summaries or providers.'});
    notice('Local-only pipeline. Start the companion on 127.0.0.1 to run analytics.');
    for (const id of ['refresh-library', 'run', 'clear-analytics']) $(id).disabled = true;
  } else {
    updateControls();
    configuration?.addEventListener('toggle', () => { if (configuration.open) initializeConfig(); });
    if (!configuration || configuration.open) initializeConfig();
  }
})();
