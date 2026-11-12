"use strict";

// Browser-only review adapter. Summary contents remain in this tab and are never uploaded.
window.createBrowserBatchReview = function(root) {
  const MAX_BYTES = 64 * 1024 * 1024;
  let records = new Map();
  let result = {schema: 'fbn-batch-review-1', reviews: {}};
  let folder = '';
  let downloaded = true;
  const folderInput = document.createElement('input');
  folderInput.type = 'file';
  folderInput.multiple = true;
  folderInput.setAttribute('webkitdirectory', '');
  folderInput.hidden = true;
  root.append(folderInput);

  async function read(file) {
    if (file.size > MAX_BYTES) throw Error(`Summary exceeds the 64 MB limit: ${file.name}`);
    return file.text();
  }
  async function hash(text) {
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
  }
  function metadata() {
    return {batch_id: 'browser', folder, output: 'Download review results to keep your ratings.', files: [...records.keys()].sort(), result};
  }
  async function parseFiles(files, selectedFolder, single = false) {
    const next = new Map();
    const sidecars = new Map();
    for (const file of files) {
      if (!single && !file.name.endsWith('.json')) continue;
      const name = single ? file.name : file.webkitRelativePath?.split('/').slice(1).join('/') || file.name;
      const text = await read(file);
      let document;
      try { document = JSON.parse(text); } catch (_) {
        if (single) throw Error('The selected file is not valid JSON.');
        continue;
      }
      if (file.name === 'batch-review-result.json') {
        if (document?.schema !== 'fbn-batch-review-1' || !document.reviews || typeof document.reviews !== 'object' || Array.isArray(document.reviews)) throw Error('Invalid existing review file.');
        sidecars.set(name.slice(0, name.lastIndexOf('/') + 1), document);
        continue;
      }
      if (!['fbn-session-summary-1', 'fbn-task-summary-1', 'fbn-task-summary-0'].includes(document?.schema)) {
        if (single) throw Error('This is not a supported FBN summary. Choose fbn-session-summary-1, fbn-task-summary-1, or older fbn-task-summary-0.');
        continue;
      }
      if (single && next.size) throw Error('Choose one summary JSON file. A downloaded review result may be selected with it.');
      next.set(name, {document, content: text, sha256: await hash(text)});
    }
    if (!next.size) throw Error(single ? 'No supported summary JSON file was selected.' : 'No supported summary files in this folder.');
    const reviews = {};
    // A downloaded review for the whole selection takes precedence over older child reviews.
    for (const [prefix, sidecar] of [...sidecars].sort(([a], [b]) => b.length - a.length)) {
      for (const [name, review] of Object.entries(sidecar.reviews)) {
        const relativeName = prefix + name;
        if (review && next.has(relativeName) && review.source_sha256 === next.get(relativeName).sha256) {
          reviews[relativeName] = review;
        }
      }
    }
    records = next;
    folder = selectedFolder || files[0].name;
    const imported = sidecars.get('');
    result = {schema: 'fbn-batch-review-1', ...imported, batch_folder: imported?.batch_folder || folder, reviews};
    downloaded = true;
    return metadata();
  }
  const adapter = {
    summaryFiles() {
      return [...records.entries()].map(([name, record]) => ({name, content: record.content, source_sha256: record.sha256}));
    },
    reset() {
      records.clear();
      result = {schema: 'fbn-batch-review-1', reviews: {}};
      folder = '';
      downloaded = true;
      folderInput.value = '';
    },
    hasPendingReview() {
      return !downloaded;
    },
    markReviewsPersisted() {
      downloaded = true;
    },
    async request(path, options) {
      const route = path.split('?')[0];
      const body = options?.body ? JSON.parse(options.body) : {};
      if (route === '/api/config') return {token: 'browser', default_folder: 'Choose a local summary folder'};
      if (route === '/api/batch' || route === '/api/open-folder') {
        if (!records.size) throw Error('Choose a summary file or folder to begin. Files remain on this device.');
        return metadata();
      }
      if (route.startsWith('/api/document/')) {
        const record = records.get(decodeURIComponent(route.slice('/api/document/'.length)));
        if (!record) throw Error('Summary not found.');
        return record;
      }
      if (route === '/api/review') {
        const record = records.get(body.file);
        if (!record || record.sha256 !== body.source_sha256) throw Error('Reload the summary before reviewing.');
        if (typeof body.will_use !== 'boolean' || !['positive', 'neutral', 'negative'].includes(body.happy_with_work) || !Number.isInteger(body.worked_score) || body.worked_score < 1 || body.worked_score > 5) throw Error('Answer all three review questions.');
        const now = new Date().toISOString();
        result.reviews[body.file] = {will_use: body.will_use, happy_with_work: body.happy_with_work, worked_score: body.worked_score, source_sha256: record.sha256, summary_id: record.document.summary_id, revision: record.document.revision, reviewed_at: now};
        result.updated_at = now;
        downloaded = false;
        return result;
      }
      throw Error('Choose a summary file or folder.');
    },
    async loadSingleFiles(files) {
      const list = Array.from(files || []);
      if (!list.length) throw Error('Choose a summary JSON file.');
      return parseFiles(list, list.length === 1 ? `Single summary · ${list[0].name}` : list[0].webkitRelativePath?.split('/')[0], true);
    },
    async loadSingleFile(file) {
      return parseFiles([file], `Single summary · ${file?.name || 'summary'}`, true);
    },
    attach(install, approve) {
      const browse = root.querySelector('#browse');
      const form = root.querySelector('#folder-form');
      const status = root.querySelector('#folder-status');
      const pick = () => folderInput.click();
      if (browse) { browse.textContent = 'Choose local folder…'; browse.onclick = pick; }
      if (form) form.onsubmit = event => { event.preventDefault(); pick(); };
      if (status) status.textContent = 'Browser-only review. Download results before closing; select the folder again to resume from a saved review file.';
      folderInput.onchange = async () => {
        if (approve) {
          if (!approve('switch folders')) return;
        } else if (!downloaded && !confirm('There are ratings not yet downloaded. Switch folders anyway?')) return;
        try {
          const files = Array.from(folderInput.files || []);
          if (!files.length) return;
          const installed = await install(await parseFiles(files, files[0].webkitRelativePath?.split('/')[0] || files[0].name), 'folder', true);
          if (installed !== false && status) status.textContent = `${records.size} summaries loaded locally. Download results before closing.`;
        } catch (error) {
          if (status) status.textContent = error.message;
        } finally { folderInput.value = ''; }
      };
      const exportButton = root.querySelector('#export');
      if (exportButton) exportButton.addEventListener('click', () => { downloaded = true; });
      window.addEventListener('beforeunload', event => { if (!downloaded) { event.preventDefault(); event.returnValue = ''; } });
    },
  };
  return adapter;
};
