/* Combined session jobs display only the validated restricted result. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const panel = byId('session-analysis-panel');
  if (!panel) return;
  let record = null;
  let active = false;
  const status = message => { byId('session-analysis-status').textContent = message; };
  const request = async (path, body) => {
    const response = await fetch('/api/session-analysis/' + path, body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
    });
    if (!response.ok) throw new Error('request_failed');
    return response.json();
  };
  const saveChoice = (choice, label, destination, destinationRequired = true) => {
    byId(choice).addEventListener('change', () => {
      byId(label).hidden = !byId(choice).checked;
      byId(destination).required = destinationRequired && byId(choice).checked;
    });
  };
  saveChoice('session-analysis-save-submission', 'session-analysis-submission-label', 'session-analysis-submission-path', false);
  saveChoice('session-analysis-save-archive', 'session-analysis-archive-label', 'session-analysis-archive-path');
  request('config').then(config => {
    if (config.model !== 'gpt-6-luna' || config.reasoning_effort !== 'medium' || config.harness !== 'codex') return;
    byId('session-analysis-profile').textContent = 'Evaluator: ' + config.model + ' · ' + config.reasoning_effort + ' reasoning · ' + config.harness;
    if (typeof config.save_submission === 'boolean') {
      byId('session-analysis-save-submission').checked = config.save_submission;
      byId('session-analysis-submission-label').hidden = !config.save_submission;
      byId('session-analysis-submission-path').required = false;
    }
    panel.hidden = false;
  }).catch(() => {});
  byId('session-analysis-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (active) return;
    active = true;
    record = null;
    byId('session-analysis-preview').hidden = true;
    byId('session-analysis-download').hidden = true;
    byId('session-analysis-run').disabled = true;
    const payload = {
      session_file: byId('session-analysis-source').value,
      save_submission: byId('session-analysis-save-submission').checked,
      save_private_archive: byId('session-analysis-save-archive').checked
    };
    const submissionPath = byId('session-analysis-submission-path').value.trim();
    const sessionName = byId('session-analysis-name').value.trim();
    if (payload.save_submission && submissionPath) payload.submission_path = submissionPath;
    if (sessionName) payload.session_name = sessionName;
    if (payload.save_private_archive) payload.private_archive_path = byId('session-analysis-archive-path').value;
    try {
      status('Analysing session…');
      let job = await request('start', payload);
      while (job.status === 'running' || job.status === 'queued') {
        await new Promise(resolve => setTimeout(resolve, 1000));
        job = await request('jobs/' + encodeURIComponent(job.job_id));
      }
      if (job.status !== 'complete' || !job.submission) {
        const failures = {
          unsupported_codex_runtime: 'The installed Codex runtime lacks a required execution option.',
          model_unavailable: 'The requested evaluator is unavailable.',
          evidence_too_large: 'This session exceeds the supported evidence size.',
          unfinished_work: 'The selected work is still unfinished.'
        };
        status(Object.prototype.hasOwnProperty.call(failures, job.error_code) ? failures[job.error_code] : 'Session analysis did not complete.');
        return;
      }
      await request('validate', {record: job.submission});
      record = job.submission;
      byId('session-analysis-preview').textContent = JSON.stringify(record, null, 2);
      byId('session-analysis-preview').hidden = false;
      byId('session-analysis-download').hidden = false;
      status('Session analysis complete. Feedback is optional and can be added in the reviewer.');
    } catch (_) {
      status('Session analysis is unavailable. Check the source and local configuration.');
    } finally {
      active = false;
      byId('session-analysis-run').disabled = false;
    }
  });
  byId('session-analysis-download').addEventListener('click', () => {
    if (!record) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2) + '\n'], {type: 'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'submission.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  });
  window.addEventListener('pagehide', () => {
    record = null;
    byId('session-analysis-preview').textContent = '';
    byId('session-analysis-source').value = '';
    byId('session-analysis-name').value = '';
    byId('session-analysis-submission-path').value = '';
    byId('session-analysis-archive-path').value = '';
  });
})();
