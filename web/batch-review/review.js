window.initBatchReview = async function(root, prefix = '', adapter = null) {
  let token;
  const $ = id => root.querySelector('[id="' + id + '"]');
  let batch;
  let index = 0;
  let current;
  let dirty = false;
  let busy = false;
  let messageCount = 0;
  let activeAdapter = adapter;
  let singleAdapter = adapter && typeof adapter.loadSingleFiles === 'function' ? adapter : null;
  let singleMode = false;
  let browserUnsaved = false;
  let reviewValidity = new Map();
  let library = null;
  let libraryBusy = false;
  let settingsBusy = false;
  let settings = null;
  let availability = null;
  let availabilityLoading = false;

  function folderControls(disabled) {
    for (const id of ['folder-input', 'load-folder', 'browse']) $(id).disabled = disabled;
    settingsControls(disabled);
  }
  function singleControls(disabled) {
    const input = $('single-file-input');
    if (input) input.disabled = disabled;
  }
  function libraryControls(disabled) {
    availabilityControls(disabled);
    settingsControls(disabled);
  }
  function availabilityControls(disabled = false) {
    const choice = $('session-analytics-available');
    const all = $('make-all-available');
    const ready = !disabled && !busy && !libraryBusy && !settingsBusy && !availabilityLoading && !adapter && Boolean(batch && availability);
    const record = availability?.files?.find(item => item.filename === batch?.files[index] && item.sha256 === current?.sha256);
    if (choice) choice.disabled = !ready || !record?.eligible;
    if (all) all.disabled = !ready || !availability.eligible_count || availability.available_count >= availability.eligible_count;
  }
  function settingsControls(disabled = false) {
    for (const id of ['default-folder-input', 'save-summary-settings', 'use-current-folder', 'reset-summary-data']) {
      const input = $(id);
      if (input) input.disabled = Boolean(disabled || busy || libraryBusy || settingsBusy || adapter);
    }
    availabilityControls(disabled);
  }
  function setSettingsStatus(message, error = false) {
    const status = $('summary-settings-status');
    if (!status) return;
    status.textContent = message || '';
    status.classList.toggle('library-error', Boolean(error));
  }
  folderControls(true);
  singleControls(true);
  libraryControls(true);
  $('save').disabled = true;
  $('export').disabled = true;
  $('previous').disabled = true;
  $('next').disabled = true;

  async function api(path, options) {
    if (activeAdapter) return activeAdapter.request(path, options);
    const response = await fetch(prefix ? prefix + path.replace(/^\/api/, '') : path, options);
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Request failed');
    return data;
  }
  async function libraryApi(path, options = {}) {
    if (adapter) throw Error('Saved summary storage is available in the local companion only.');
    const response = await fetch(path, options);
    let data = {};
    try { data = await response.json(); } catch (_) { /* empty response */ }
    if (!response.ok) throw Error(data.error || 'Saved summary storage request failed.');
    return data;
  }
  function setLibraryStatus(message, error = false) {
    const status = $('library-status');
    if (!status) return;
    status.textContent = message || '';
    status.classList.toggle('library-error', Boolean(error));
  }
  function libraryItems(data) {
    const items = data?.files || data?.sessions || data?.items || [];
    return Array.isArray(items) ? items : [];
  }
  function renderAvailability() {
    const total = batch?.files.length || 0;
    const available = availability?.available_count || 0;
    if ($('library-count')) $('library-count').textContent = `${available} out of ${total} ${total === 1 ? 'summary' : 'summaries'} available for session analytics`;
    const global = availability?.global_available_count ?? library?.session_summary_count ?? library?.analytics_count ?? 0;
    if ($('analytics-global-count')) $('analytics-global-count').textContent = global > available ? `Analytics currently includes ${global} summaries across all selected folders.` : '';
    const record = availability?.files?.find(item => item.filename === batch?.files[index] && item.sha256 === current?.sha256);
    if ($('session-analytics-available')) $('session-analytics-available').checked = Boolean(record?.available);
    const help = $('session-analytics-help');
    if (help) help.textContent = adapter ? 'Session analytics is available in the local companion.' : !current ? 'Choose a session summary to set its availability.' : !availability ? 'Analytics availability could not be read. Load the folder again to retry.' : !record?.eligible ? 'Only finalized session summaries can be used for session analytics.' : 'Saved immediately. Your review answers are saved separately.';
    availabilityControls();
  }
  async function refreshLibrary(showStatus = false) {
    if (adapter) {
      library = {files: []};
      renderAvailability();
      if (showStatus) setLibraryStatus('Session analytics is available in the local companion.');
      return null;
    }
    try {
      library = await libraryApi('/api/task-library/sessions');
      renderAvailability();
      return library;
    } catch (error) {
      setLibraryStatus(error.message, true);
      return null;
    }
  }
  function availabilitySource() {
    if (!batch) throw Error('Load a folder or session summary first.');
    if (!activeAdapter) return {batch_id: batch.batch_id};
    if (typeof activeAdapter.summaryFiles !== 'function') throw Error('Reopen this summary to set analytics availability.');
    return {files: activeAdapter.summaryFiles()};
  }
  async function refreshAvailability() {
    availability = null;
    if (adapter || !batch) { renderAvailability(); return; }
    const selectedBatch = batch;
    availabilityLoading = true;
    availabilityControls();
    try {
      const data = await libraryApi('/api/task-library/availability/status', {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-Review-Token': token}, body: JSON.stringify(availabilitySource()),
      });
      if (batch === selectedBatch) { availability = data; setLibraryStatus(''); }
    } catch (error) {
      if (batch === selectedBatch) setLibraryStatus(`Could not read analytics availability: ${error.message}`, true);
    } finally {
      availabilityLoading = false;
      renderAvailability();
    }
  }
  async function changeAvailability(enabled, all = false) {
    if (busy || libraryBusy || settingsBusy || availabilityLoading || adapter || !batch || !availability) { renderAvailability(); return; }
    const records = all ? availability.files.filter(item => item.eligible) : availability.files.filter(item => item.filename === batch.files[index] && item.sha256 === current?.sha256 && item.eligible);
    if (!records.length) { renderAvailability(); return; }
    const source = availabilitySource();
    const payload = source.batch_id ? {...source, filenames: records.map(item => item.filename), source_sha256: Object.fromEntries(records.map(item => [item.filename, item.sha256])), enabled} : {...source, enabled};
    if (!source.batch_id && enabled) {
      const selectedHashes = new Set(records.map(item => item.sha256));
      payload.reviews = Object.values(batch.result.reviews || {}).filter(review => selectedHashes.has(review.source_sha256));
    }
    busy = true;
    libraryBusy = true;
    folderControls(true);
    singleControls(true);
    for (const id of ['save', 'export', 'previous', 'next', 'jump']) $(id).disabled = true;
    setLibraryStatus('Updating session analytics availability…');
    try {
      availability = await libraryApi('/api/task-library/availability', {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-Review-Token': token}, body: JSON.stringify(payload),
      });
      if (!source.batch_id && payload.reviews?.length) {
        browserUnsaved = false;
        activeAdapter?.markReviewsPersisted?.();
      }
      setLibraryStatus(all ? 'All eligible loaded sessions are available for session analytics.' : enabled ? 'This session is available for session analytics.' : 'This session is no longer available for session analytics.');
    } catch (error) { setLibraryStatus(`Could not update analytics availability: ${error.message}`, true); }
    finally {
      busy = false;
      libraryBusy = false;
      folderControls(false);
      singleControls(false);
      $('save').disabled = !current;
      $('export').disabled = !batch;
      $('previous').disabled = !batch || index === 0;
      $('next').disabled = !batch || index === batch.files.length - 1;
      $('jump').disabled = !batch;
      renderAvailability();
    }
  }
  if ($('session-analytics-available')) $('session-analytics-available').onchange = event => changeAvailability(event.target.checked);
  if ($('make-all-available')) $('make-all-available').onclick = () => changeAvailability(true, true);
  function clearLoadedView() {
    if (singleAdapter && typeof singleAdapter.reset === 'function') singleAdapter.reset();
    if (adapter && adapter !== singleAdapter && typeof adapter.reset === 'function') adapter.reset();
    activeAdapter = adapter;
    singleMode = false;
    browserUnsaved = false;
    batch = null;
    current = null;
    availability = null;
    index = 0;
    dirty = false;
    messageCount = 0;
    reviewValidity = new Map();
    try { sessionStorage.removeItem('fbn-session-review-folder'); } catch (_) { /* private mode */ }
    $('review').reset();
    $('title').textContent = 'No saved summary selected';
    $('meta').textContent = '';
    $('request').textContent = 'Add a folder or JSON summary above to begin.';
    for (const id of ['followups', 'outputs', 'messages', 'jump']) $(id).replaceChildren();
    for (const id of ['position', 'folder', 'outputpath', 'single-file-status', 'status', 'raw']) $(id).textContent = '';
    $('rawdetails').open = false;
    $('more').hidden = true;
    $('progresslabel').textContent = '0 of 0 reviewed';
    $('progress').max = 1;
    $('progress').value = 0;
    for (const id of ['save', 'export', 'previous', 'next']) $(id).disabled = true;
    $('folder-input').value = '';
    $('folder-status').textContent = 'Blank slate. Choose a folder or add a summary to begin.';
    for (const id of ['single-file-input']) if ($(id)) $(id).value = '';
    renderAvailability();
  }
  async function refreshSettings() {
    if (adapter) {
      setSettingsStatus('These settings are available in the local companion.');
      return null;
    }
    try {
      settings = await libraryApi('/api/task-library/settings');
      $('default-folder-input').value = settings.default_folder || '';
      return settings;
    } catch (error) {
      setSettingsStatus(error.message, true);
      return null;
    }
  }
  async function resumeStartup() {
    if (!adapter && settings?.start_blank) {
      try {
        settings = await libraryApi('/api/task-library/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({start_blank: false})});
      } catch (error) { setSettingsStatus(error.message, true); }
    }
  }
  const settingsForm = $('summary-settings-form');
  if (settingsForm) settingsForm.onsubmit = async event => {
    event.preventDefault();
    if (busy || libraryBusy || settingsBusy || adapter) return;
    settingsBusy = true;
    settingsControls(true);
    try {
      settings = await libraryApi('/api/task-library/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({default_folder: $('default-folder-input').value.trim(), start_blank: false})});
      $('default-folder-input').value = settings.default_folder || '';
      $('folder-input').value = settings.default_folder || library?.folder || library?.library_folder || '';
      try { sessionStorage.removeItem('fbn-session-review-folder'); } catch (_) { /* private mode */ }
      setSettingsStatus(settings.default_folder ? 'Default folder saved. It will open on your next visit.' : 'Default cleared. Saved summaries will open on your next visit.');
    } catch (error) { setSettingsStatus(error.message, true); }
    finally { settingsBusy = false; settingsControls(); }
  };
  const useCurrentFolder = $('use-current-folder');
  if (useCurrentFolder) useCurrentFolder.onclick = () => {
    $('default-folder-input').value = !singleMode && batch?.folder ? batch.folder : $('folder-input').value;
  };
  const resetData = $('reset-summary-data');
  if (resetData) resetData.onclick = async () => {
    if (busy || libraryBusy || settingsBusy || adapter) return;
    if (!confirm('Clear all loaded summaries, saved summary copies and their reviews from this app? Unsaved answers will be discarded. Original source files, source-folder reviews, and previously generated analytics reports stay on your computer.')) return;
    settingsBusy = true;
    busy = true;
    settingsControls(true);
    folderControls(true);
    singleControls(true);
    libraryControls(true);
    for (const id of ['save', 'export', 'previous', 'next']) $(id).disabled = true;
    try {
      const data = await libraryApi('/api/task-library/reset', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
      settings = {...settings, ...data, start_blank: true};
      clearLoadedView();
      await refreshLibrary();
      setLibraryStatus('All saved summaries and their reviews have been cleared.');
      setSettingsStatus('Loaded data cleared. The app will start blank until you load summaries again.');
    } catch (error) { setSettingsStatus(error.message, true); }
    finally {
      settingsBusy = false;
      busy = false;
      folderControls(false);
      singleControls(false);
      libraryControls(false);
      settingsControls();
      $('save').disabled = !current;
      $('export').disabled = !batch;
      $('previous').disabled = !batch || index === 0;
      $('next').disabled = !batch || index === batch.files.length - 1;
    }
  };
  function textBlock(parent, text, cls = 'text') {
    const element = document.createElement('div');
    element.className = cls;
    element.textContent = typeof text === 'string' ? text : JSON.stringify(text, null, 2);
    parent.append(element);
  }
  function updateProgress() {
    const count = batch.files.filter(file => isReviewed(file)).length;
    $('progresslabel').textContent = `${count} of ${batch.files.length} reviewed`;
    $('progress').max = batch.files.length;
    $('progress').value = count;
    Array.from($('jump').options).forEach((option, i) => {
      option.textContent = `${isReviewed(option.value) ? '✓' : '○'} ${i + 1}. ${option.value}`;
    });
  }
  function isReviewed(file) {
    return Boolean(batch && batch.result.reviews[file]) && reviewValidity.get(file) !== false;
  }
  function moreMessages() {
    const messages = current.document.conversation?.messages || [];
    messages.slice(messageCount, messageCount + 40).forEach(message => {
      const element = document.createElement('div');
      element.className = 'message';
      const heading = document.createElement('b');
      heading.textContent = `${message.role || 'Unknown'} · ${message.timestamp || ''}`;
      element.append(heading);
      textBlock(element, message.text || 'No text recorded');
      $('messages').append(element);
    });
    messageCount += 40;
    $('more').hidden = messageCount >= messages.length;
  }
  async function show(position) {
    if (busy) return;
    if (dirty && !confirm('Discard your unsaved answers for this summary?')) {
      $('jump').value = batch.files[index];
      return;
    }
    busy = true;
    availabilityControls();
    $('save').disabled = true;
    try {
      const loaded = await api('/api/document/' + encodeURIComponent(batch.files[position]) + '?batch_id=' + encodeURIComponent(batch.batch_id));
      index = position;
      current = loaded;
      dirty = false;
      $('review').reset();
      const document = current.document;
      const description = document.nature?.description || {};
      $('title').textContent = batch.files[index];
      $('meta').textContent = `${document.configuration?.config || 'Configuration unknown'} · ${document.session?.started_at || document.created_at || 'Date unknown'} · Revision ${document.revision ?? 'unknown'}`;
      $('request').textContent = description.initial_request || 'No initial request recorded';
      for (const [id, items] of [['followups', description.subsequent_requests], ['outputs', description.recorded_outputs]]) {
        $(id).replaceChildren();
        (items?.length ? items : ['None recorded']).forEach(item => textBlock($(id), item));
      }
      $('messages').replaceChildren();
      messageCount = 0;
      moreMessages();
      $('rawdetails').open = false;
      $('raw').textContent = '';
      $('jump').value = batch.files[index];
      $('position').textContent = `${index + 1} / ${batch.files.length}`;
      $('previous').disabled = index === 0;
      $('next').disabled = index === batch.files.length - 1;
      const saved = batch.result.reviews[batch.files[index]];
      const valid = saved && saved.source_sha256 === current.sha256;
      reviewValidity.set(batch.files[index], Boolean(valid));
      if (valid) {
        for (const key of ['will_use', 'happy_with_work', 'worked_score']) {
          const value = key === 'happy_with_work' && typeof saved[key] === 'boolean' ? (saved[key] ? 'positive' : 'negative') : saved[key];
          const input = $('review').querySelector(`input[name="${key}"][value="${value}"]`);
          if (input) input.checked = true;
        }
      }
      $('status').textContent = valid ? 'Saved review loaded. You can change your answers.' : saved ? 'Summary changed since your saved review. Please rate it again.' : 'Not reviewed yet.';
      updateProgress();
      renderAvailability();
    } catch (error) {
      $('status').textContent = error.message;
    } finally {
      busy = false;
      $('save').disabled = !current;
      availabilityControls();
    }
  }
  for (let score = 1; score <= 5; score++) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'radio';
    input.name = 'worked_score';
    input.value = score;
    input.required = true;
    label.append(input, String(score));
    $('scores').append(label);
  }
  $('review').onchange = () => { dirty = true; $('status').textContent = 'Unsaved answers'; };
  $('review').onsubmit = async event => {
    event.preventDefault();
    if (busy || !current) return;
    busy = true;
    $('save').disabled = true;
    let storedForAnalytics = false;
    try {
      const form = new FormData($('review'));
      batch.result = await api('/api/review', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Review-Token': token},
        body: JSON.stringify({
          batch_id: batch.batch_id,
          file: batch.files[index],
          source_sha256: current.sha256,
          will_use: form.get('will_use') === 'true',
          happy_with_work: form.get('happy_with_work'),
          worked_score: Number(form.get('worked_score')),
        }),
      });
      if (singleMode && !adapter && availability?.files?.some(item => item.sha256 === current.sha256 && item.available)) {
        const review = batch.result.reviews[batch.files[index]];
        await libraryApi('/api/task-library/review', {
          method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(review),
        });
        storedForAnalytics = true;
        activeAdapter?.markReviewsPersisted?.();
      }
      dirty = false;
      if (singleMode) browserUnsaved = !storedForAnalytics;
      reviewValidity.set(batch.files[index], true);
      updateProgress();
      const next = batch.files.findIndex((_, i) => i > index && !isReviewed(batch.files[i]));
      const remaining = next < 0 ? batch.files.findIndex(file => !isReviewed(file)) : next;
      busy = false;
      if (remaining >= 0) {
        await show(remaining);
        $('status').textContent = storedForAnalytics ? 'Review saved for session analytics. Ready for this session.' : activeAdapter ? 'Review kept in this tab. Download results to retain it. Ready for this session.' : 'Previous review saved. Ready for this session.';
        window.scrollTo(0, 0);
      } else {
        $('status').textContent = storedForAnalytics ? 'Review saved for session analytics. You can also download a review copy.' : activeAdapter ? 'All summaries reviewed in this tab. Download review results to retain your answers.' : 'Saved. All summaries have a review. You can revisit and edit any answer.';
      }
    } catch (error) {
      $('status').textContent = 'Save failed: ' + error.message;
    } finally {
      busy = false;
      $('save').disabled = false;
    }
  };
  $('previous').onclick = () => show(index - 1);
  $('next').onclick = () => show(index + 1);
  $('jump').onchange = event => show(batch.files.indexOf(event.target.value));
  $('more').onclick = moreMessages;
  $('rawdetails').ontoggle = () => {
    if ($('rawdetails').open) $('raw').textContent = JSON.stringify(current.document, null, 2);
  };
  $('export').onclick = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(batch.result, null, 2)], {type: 'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'batch-review-result.json';
    link.click();
    browserUnsaved = false;
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  window.addEventListener('beforeunload', event => {
    if (dirty || browserUnsaved) { event.preventDefault(); event.returnValue = ''; }
  });
  function post(path, data) {
    return api(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Review-Token': token}, body: JSON.stringify(data)});
  }
  function confirmSwitch(action) {
    const pending = browserUnsaved || Boolean(activeAdapter && typeof activeAdapter.hasPendingReview === 'function' && activeAdapter.hasPendingReview());
    const reasons = [];
    if (dirty) reasons.push('unsaved answers');
    if (pending) reasons.push('a saved review that has not been downloaded');
    if (!reasons.length) return true;
    return confirm(`Discard ${reasons.join(' and ')} and ${action}?`);
  }
  async function installBatch(loaded, mode = 'current', approved = false) {
    if (!approved && !confirmSwitch(mode === 'single' ? 'open another summary' : 'switch folders')) return false;
    if (mode === 'folder') {
      activeAdapter = adapter;
      singleMode = false;
      browserUnsaved = false;
    } else if (mode === 'single') {
      activeAdapter = singleAdapter || activeAdapter;
      singleMode = true;
      browserUnsaved = false;
    }
    batch = loaded;
    availability = null;
    $('export').disabled = false;
    if (!activeAdapter) {
      try { sessionStorage.setItem('fbn-session-review-folder', batch.folder); } catch (_) { /* private mode */ }
    }
    current = null;
    dirty = false;
    reviewValidity = new Map(batch.files.map(file => [file, Boolean(batch.result.reviews[file])]));
    $('review').reset();
    $('folder').textContent = batch.folder;
    $('folder-input').value = singleMode ? '' : batch.folder;
    $('outputpath').textContent = batch.output;
    $('jump').replaceChildren();
    batch.files.forEach(file => {
      const option = document.createElement('option');
      option.value = file;
      $('jump').append(option);
    });
    await show(Math.max(0, batch.files.findIndex(file => !batch.result.reviews[file])));
    await refreshAvailability();
    return true;
  }
  async function ensureBrowserAdapter() {
    if (singleAdapter) return singleAdapter;
    if (typeof window.createBrowserBatchReview !== 'function') {
      await new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = '/batch-review/browser.js';
        script.onload = resolve;
        script.onerror = () => reject(Error('Single-file reader is unavailable.'));
        document.head.append(script);
      });
    }
    if (typeof window.createBrowserBatchReview !== 'function') throw Error('Single-file reader is unavailable.');
    singleAdapter = window.createBrowserBatchReview(root);
    return singleAdapter;
  }
  async function loadSingle(files) {
    if (busy) return;
    if (!confirmSwitch('open another summary')) return;
    busy = true;
    folderControls(true);
    singleControls(true);
    $('save').disabled = true;
    $('export').disabled = true;
    $('previous').disabled = true;
    $('next').disabled = true;
    const previousAdapter = activeAdapter;
    const previousMode = singleMode;
    try {
      const helper = await ensureBrowserAdapter();
      const loaded = await helper.loadSingleFiles(files);
      activeAdapter = helper;
      singleMode = true;
      browserUnsaved = false;
      busy = false;
      await installBatch(loaded, 'single', true);
      await resumeStartup();
      $('single-file-status').textContent = `Loaded ${batch.files[0]} in browser memory. Download review results before closing.`;
      $('folder-status').textContent = 'Single summary loaded. Choose a folder to return to batch review.';
    } catch (error) {
      activeAdapter = previousAdapter;
      singleMode = previousMode;
      $('single-file-status').textContent = 'Could not open summary: ' + error.message;
    } finally {
      busy = false;
      folderControls(false);
      singleControls(false);
      $('save').disabled = !current;
      $('export').disabled = !batch;
    }
  }
  const singleInput = $('single-file-input');
  if (singleInput) singleInput.onchange = event => {
    const files = Array.from(event.target.files || []);
    if (files.length) loadSingle(files);
    event.target.value = '';
  };
  async function loadFolder(folder) {
    if (busy) return false;
    if (!confirmSwitch('switch folders')) return false;
    busy = true;
    folderControls(true);
    singleControls(true);
    $('save').disabled = true;
    $('export').disabled = true;
    $('previous').disabled = true;
    $('next').disabled = true;
    const previousAdapter = activeAdapter;
    const previousMode = singleMode;
    activeAdapter = adapter;
    singleMode = false;
    try {
      const loaded = await post('/api/open-folder', {folder});
      busy = false;
      await installBatch(loaded, 'folder', true);
      await resumeStartup();
      $('folder-status').textContent = `Loaded ${batch.files.length} summaries.`;
      $('single-file-status').textContent = '';
      return true;
    } catch (error) {
      activeAdapter = previousAdapter;
      singleMode = previousMode;
      $('folder-status').textContent = 'Could not load folder: ' + error.message;
      return false;
    } finally {
      busy = false;
      folderControls(false);
      singleControls(false);
      $('save').disabled = !current;
      $('export').disabled = !batch;
    }
  }
  let pickerFolder;
  let pickerParent;
  async function browseFolder(folder) {
    $('picker-status').textContent = 'Loading folders…';
    $('choose-folder').disabled = true;
    const previousAdapter = activeAdapter;
    if (singleMode) activeAdapter = adapter;
    try {
      const listing = await post('/api/folders', {folder});
      pickerFolder = listing.folder;
      pickerParent = listing.parent;
      $('picker-path').textContent = pickerFolder;
      $('directory-list').replaceChildren();
      listing.directories.forEach(name => {
        const button = document.createElement('button');
        button.textContent = '📁 ' + name;
        button.onclick = () => browseFolder(pickerFolder.replace(/\/$/, '') + '/' + name);
        $('directory-list').append(button);
      });
      $('picker-status').textContent = listing.directories.length ? 'Open a subfolder, or use the current folder.' : 'No subfolders. You can use the current folder.';
      $('choose-folder').disabled = false;
    } catch (error) {
      $('picker-status').textContent = error.message;
    } finally {
      activeAdapter = previousAdapter;
    }
  }
  $('folder-form').onsubmit = event => { event.preventDefault(); loadFolder($('folder-input').value); };
  $('browse').onclick = () => {
    if (busy) return;
    $('folder-picker').showModal();
    browseFolder($('folder-input').value || batch?.folder);
  };
  $('parent-folder').onclick = () => browseFolder(pickerParent);
  $('choose-folder').onclick = async () => {
    if (await loadFolder(pickerFolder)) $('folder-picker').close();
    else $('picker-status').textContent = $('folder-status').textContent;
  };
  $('cancel-picker').onclick = () => $('folder-picker').close();
  try {
    const config = await api('/api/config');
    token = config.token;
    let folder = config.default_folder;
    if (!adapter) {
      try { folder = sessionStorage.getItem('fbn-session-review-folder') || folder; } catch (_) { /* private mode */ }
    }
    const savedLibrary = await refreshLibrary();
    const savedSettings = await refreshSettings();
    folder = savedSettings?.default_folder || savedLibrary?.folder || savedLibrary?.library_folder || folder;
    $('folder-input').value = folder || '';
    if (savedSettings?.start_blank) {
      clearLoadedView();
    } else if (savedLibrary && !libraryItems(savedLibrary).length && !savedSettings?.default_folder) {
      $('folder-status').textContent = 'Add a summary to start reviewing.';
      $('title').textContent = 'No saved summary selected';
      $('request').textContent = 'Add a folder or JSON summary above to begin.';
    } else {
      await loadFolder(folder);
    }
  } catch (error) {
    $('status').textContent = error.message;
  } finally {
    folderControls(false);
    singleControls(false);
    libraryControls(Boolean(adapter));
    if (adapter) adapter.attach(installBatch, confirmSwitch);
  }
};
