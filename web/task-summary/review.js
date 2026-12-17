// Restricted records use their own validated in-memory path, never the private summary library.
window.FBNRestrictedRecords = (() => {
  const schema = {"type":"object","properties":{"schema":{"type":"string","enum":["fbn-session-submission-1"]},"record_id":{"type":"string","format":"uuid4"},"revision":{"type":"integer","minimum":1,"maximum":1000000000000000},"scope":{"type":"object","properties":{"unit":{"type":"string","enum":["session"]},"execution_status":{"type":"string","enum":["completed","interrupted","incomplete","unknown"]},"interval_complete":{"type":["boolean","null"]},"source_coverage":{"type":"string","enum":["complete","partial","unknown"]}},"required":["unit","execution_status","interval_complete","source_coverage"],"additionalProperties":false},"tools":{"type":"object","properties":{"total_calls":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"counts":{"type":"object","properties":{"terminal":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"file":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"search":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"browser":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"other":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000}},"required":["terminal","file","search","browser","other"],"additionalProperties":false},"counts_complete":{"type":["boolean","null"]}},"required":["total_calls","counts","counts_complete"],"additionalProperties":false},"work_setup":{"type":"array","items":{"type":"object","properties":{"harness":{"type":"string","enum":["codex","claude-code","claude-chat","claude-cowork","gemini-cli","opencode","pi","dsh","antigravity","unknown"]},"provider":{"type":"string","maxLength":100,"pattern":"^(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\\s\\S]))[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\\s\\S])"},"model":{"type":"string","maxLength":100,"pattern":"^(?:(?:anthropic|openai|google|meta-llama|deepseek|qwen|mistralai|x-ai|moonshotai|minimax)/)?(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\\s\\S]))[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\\s\\S])"},"reasoning_effort":{"type":"string","enum":["none","minimal","low","medium","high","xhigh","max","ultra","unknown"]},"runtime_version":{"type":["string","null"],"format":"public_version"},"permissions":{"type":"array","items":{"type":"string","enum":["read-only","workspace-write","danger-full-access","full-access","external-sandbox","on-request","never","untrusted","on-failure","user","auto_review","unknown"]}},"variant":{"type":"string","maxLength":100,"pattern":"^(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\\s\\S]))[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\\s\\S])"}},"required":["harness","provider","model","reasoning_effort","runtime_version","permissions"],"additionalProperties":false}},"setup_segments":{"type":"array","items":{"type":"object","properties":{"segment":{"type":"integer","minimum":1,"maximum":1000000000000000},"setup":{"type":"object","properties":{"harness":{"type":"string","enum":["codex","claude-code","claude-chat","claude-cowork","gemini-cli","opencode","pi","dsh","antigravity","unknown"]},"provider":{"type":"string","maxLength":100,"pattern":"^(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\\s\\S]))[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\\s\\S])"},"model":{"type":"string","maxLength":100,"pattern":"^(?:(?:anthropic|openai|google|meta-llama|deepseek|qwen|mistralai|x-ai|moonshotai|minimax)/)?(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\\s\\S]))[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\\s\\S])"},"reasoning_effort":{"type":"string","enum":["none","minimal","low","medium","high","xhigh","max","ultra","unknown"]},"runtime_version":{"type":["string","null"],"format":"public_version"},"permissions":{"type":"array","items":{"type":"string","enum":["read-only","workspace-write","danger-full-access","full-access","external-sandbox","on-request","never","untrusted","on-failure","user","auto_review","unknown"]}},"variant":{"type":"string","maxLength":100,"pattern":"^(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\\s\\S]))[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\\s\\S])"}},"required":["harness","provider","model","reasoning_effort","runtime_version","permissions"],"additionalProperties":false},"work_turns":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"usage":{"type":"object","properties":{"input_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"cached_input_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"output_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"reasoning_output_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"total_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"missing":{"type":"boolean"},"partial":{"type":"boolean"}},"required":["input_tokens","cached_input_tokens","output_tokens","reasoning_output_tokens","total_tokens","missing","partial"],"additionalProperties":false},"status_counts":{"type":"object","properties":{"completed":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"interrupted":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"incomplete":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"unknown":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000}},"required":["completed","interrupted","incomplete","unknown"],"additionalProperties":false}},"required":["segment","setup","work_turns","usage","status_counts"],"additionalProperties":false}},"timing":{"type":"object","properties":{"elapsed_minutes":{"type":["number","null"],"minimum":0,"maximum":1000000000000000},"first_token_ms":{"type":["number","null"],"minimum":0,"maximum":1000000000000000},"work_turns":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"subsequent_instructions":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"work_start_date":{"type":["string","null"],"format":"date"},"work_date":{"type":["string","null"],"format":"date"}},"required":["elapsed_minutes","first_token_ms","work_turns","subsequent_instructions"],"additionalProperties":false},"work_usage":{"type":"object","properties":{"input_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"cached_input_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"output_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"reasoning_output_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"total_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"missing":{"type":"boolean"},"partial":{"type":"boolean"}},"required":["input_tokens","cached_input_tokens","output_tokens","reasoning_output_tokens","total_tokens","missing","partial"],"additionalProperties":false},"analytics":{"type":"object","properties":{"classification":{"type":"object","properties":{"primary_category":{"type":"string","enum":["coding","research","writing","data","operations","other","unknown"]},"secondary_categories":{"type":"array","items":{"type":"string","enum":["coding","research","writing","data","operations","other","unknown"]}},"difficulty":{"type":"string","enum":["routine","complex","unknown"]},"multiple_objectives":{"type":["boolean","null"]}},"required":["primary_category","secondary_categories","difficulty","multiple_objectives"],"additionalProperties":false},"outcomes":{"type":"object","properties":{"acceptance":{"type":"object","properties":{"label":{"type":"string","enum":["accepted","partially_accepted","rejected","unknown"]},"scope":{"type":"string","enum":["whole_session","specific_result","prior_or_external","unclear"]},"applies_to_latest_scope":{"type":["boolean","null"]},"confidence":{"type":"string","enum":["high","medium","low","unknown"]},"basis":{"type":"string","enum":["explicit_user_statement","contextual_inference","recorded_check","none"]},"unknown_reasons":{"type":"array","items":{"type":"string","enum":["no_feedback","ambiguous_target","conflicting_evidence","latest_result_unreviewed","multiple_objectives_unresolved","missing_attachment_content","incomplete_analysis","no_process_appraisal","no_success_evidence","bounded_check_only","scope_not_established","unverified_technical_success","no_explicit_use_decision","insufficient_evidence","unsupported_or_invalid_evidence","missing_basis","ambiguous_or_external_scope","invalid_target","substantive_result_after_feedback","no_matching_current_user_statement","no_explicit_mixed_appraisal","no_relevant_current_user_reaction","no_recorded_check_evidence","checks_do_not_establish_satisfaction","other"]}}},"required":["label","scope","applies_to_latest_scope","confidence","basis","unknown_reasons"],"additionalProperties":false},"satisfaction":{"type":"object","properties":{"label":{"type":"string","enum":["positive","mixed","negative","unknown"]},"scope":{"type":"string","enum":["whole_session","specific_result","prior_or_external","unclear"]},"applies_to_latest_scope":{"type":["boolean","null"]},"confidence":{"type":"string","enum":["high","medium","low","unknown"]},"basis":{"type":"string","enum":["explicit_user_statement","contextual_inference","recorded_check","none"]},"unknown_reasons":{"type":"array","items":{"type":"string","enum":["no_feedback","ambiguous_target","conflicting_evidence","latest_result_unreviewed","multiple_objectives_unresolved","missing_attachment_content","incomplete_analysis","no_process_appraisal","no_success_evidence","bounded_check_only","scope_not_established","unverified_technical_success","no_explicit_use_decision","insufficient_evidence","unsupported_or_invalid_evidence","missing_basis","ambiguous_or_external_scope","invalid_target","substantive_result_after_feedback","no_matching_current_user_statement","no_explicit_mixed_appraisal","no_relevant_current_user_reaction","no_recorded_check_evidence","checks_do_not_establish_satisfaction","other"]}}},"required":["label","scope","applies_to_latest_scope","confidence","basis","unknown_reasons"],"additionalProperties":false},"task_success":{"type":"object","properties":{"label":{"type":"string","enum":["succeeded","partially_succeeded","failed","unknown"]},"scope":{"type":"string","enum":["whole_session","specific_result","prior_or_external","unclear"]},"applies_to_latest_scope":{"type":["boolean","null"]},"confidence":{"type":"string","enum":["high","medium","low","unknown"]},"basis":{"type":"string","enum":["explicit_user_statement","contextual_inference","recorded_check","none"]},"unknown_reasons":{"type":"array","items":{"type":"string","enum":["no_feedback","ambiguous_target","conflicting_evidence","latest_result_unreviewed","multiple_objectives_unresolved","missing_attachment_content","incomplete_analysis","no_process_appraisal","no_success_evidence","bounded_check_only","scope_not_established","unverified_technical_success","no_explicit_use_decision","insufficient_evidence","unsupported_or_invalid_evidence","missing_basis","ambiguous_or_external_scope","invalid_target","substantive_result_after_feedback","no_matching_current_user_statement","no_explicit_mixed_appraisal","no_relevant_current_user_reaction","no_recorded_check_evidence","checks_do_not_establish_satisfaction","other"]}}},"required":["label","scope","applies_to_latest_scope","confidence","basis","unknown_reasons"],"additionalProperties":false}},"required":["acceptance","satisfaction","task_success"],"additionalProperties":false},"signals":{"type":"object","properties":{"followup_intent_counts":{"type":"object","properties":{"correction":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"refinement":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"clarification":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"new_requirement":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"exploration":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"authorization":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"status_request":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"topic_change":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"other":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"unknown":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000}},"required":["correction","refinement","clarification","new_requirement","exploration","authorization","status_request","topic_change","other","unknown"],"additionalProperties":false},"reaction_counts":{"type":"object","properties":{"acceptance":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"partial_acceptance":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"rejection":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"iteration_request":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"positive_experience":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"negative_experience":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"success_report":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"failure_report":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"withdrawal":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000}},"required":["acceptance","partial_acceptance","rejection","iteration_request","positive_experience","negative_experience","success_report","failure_report","withdrawal"],"additionalProperties":false},"correction_message_lower_bound":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"unknown_intent_messages":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"substantive_followup_messages":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"correction_count_complete_for_retained_messages":{"type":["boolean","null"]},"acceptance_after_observed_corrections":{"type":["boolean","null"]},"explicit_acceptance_delay_minutes":{"type":["number","null"],"minimum":0,"maximum":1000000000000000},"negative_experience_detected":{"type":["boolean","null"]},"success_report_events":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"failure_report_events":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"iteration_ever_requested":{"type":["boolean","null"]},"iteration_kinds":{"type":"array","items":{"type":"string","enum":["correction","refinement","new_requirement"]}},"iteration_state":{"type":"string","enum":["unknown","closed_by_user","response_recorded_unconfirmed","open_request"]}},"required":["followup_intent_counts","reaction_counts","correction_message_lower_bound","unknown_intent_messages","substantive_followup_messages","correction_count_complete_for_retained_messages","acceptance_after_observed_corrections","explicit_acceptance_delay_minutes","negative_experience_detected","success_report_events","failure_report_events","iteration_ever_requested","iteration_kinds","iteration_state"],"additionalProperties":false}},"required":["classification","outcomes","signals"],"additionalProperties":false},"quality":{"type":"object","properties":{"processing_status":{"type":"string","enum":["complete"]},"source_coverage":{"type":"string","enum":["complete","partial","unknown"]},"analysis_coverage":{"type":"string","enum":["all_retained_messages_declared","partial","unknown"]},"quote_validation":{"type":"string","enum":["passed","partial","unknown"]},"validated_evidence_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"rejected_evidence_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"downgraded_claim_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"excluded_message_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"retained_message_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"inspected_message_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"tool_event_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"inspected_tool_event_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"omitted_tool_event_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"attachment_reference_count":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"input_truncated":{"type":"boolean"},"tool_coverage":{"type":"string","enum":["none","complete","partial","unknown"]},"warning_codes":{"type":"array","items":{"type":"string","enum":["partial_source_coverage","partial_usage","unknown_configuration","unsupported_event","known_tool_refs_in_message_coverage","rejected_evidence","downgraded_claims","attachment_content_unavailable","excluded_messages","model_identity_unverified","other"]}}},"required":["processing_status","source_coverage","analysis_coverage","quote_validation","validated_evidence_count","rejected_evidence_count","downgraded_claim_count","excluded_message_count","retained_message_count","inspected_message_count","tool_event_count","inspected_tool_event_count","omitted_tool_event_count","attachment_reference_count","input_truncated","tool_coverage","warning_codes"],"additionalProperties":false},"provenance":{"type":"object","properties":{"skill_version":{"type":"string","enum":["1.0.0"]},"pipeline_version":{"type":"string","enum":["1.0.0"]},"submission_contract":{"type":"string","enum":["fbn-session-submission-1"]},"evaluator":{"type":"object","properties":{"harness":{"type":"string","enum":["codex","opencode-go","claude-chat","claude-cowork","claude-code","antigravity","unknown"]},"model":{"type":"string","enum":["unknown","gpt-6.1-luna","gpt-6-luna","gpt-6.1-sol","gpt-6-sol","gpt-6-astra","gpt-6.1-terra","gpt-5.4","gpt-5.3-codex","gpt-5.2-codex","gpt-5.2","gpt-5.1-codex","gpt-5.1-codex-mini","gpt-5","gpt-4.1","gpt-4o","claude-opus-4-6","claude-sonnet-4-6","gemini-3-pro","gemini-3-flash","gemini-4-hydrogen","deepseek-v4.1-flash"]},"reasoning_effort":{"type":"string","enum":["none","minimal","low","medium","high","xhigh","max","ultra","unknown"]},"model_identity":{"type":"string","enum":["reported_match","unverified"]},"transport":{"type":"string","enum":["opencode-go-chat","antigravity-cli"]},"reasoning_effort_source":{"type":"string","enum":["requested"]}},"required":["harness","model","reasoning_effort","model_identity"],"additionalProperties":false},"evaluation_usage":{"type":"object","properties":{"input_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"cached_input_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"output_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"reasoning_output_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"total_tokens":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000},"missing":{"type":"boolean"},"partial":{"type":"boolean"}},"required":["input_tokens","cached_input_tokens","output_tokens","reasoning_output_tokens","total_tokens","missing","partial"],"additionalProperties":false},"model_requests":{"type":["integer","null"],"minimum":0,"maximum":1000000000000000}},"required":["skill_version","pipeline_version","submission_contract","evaluator","evaluation_usage","model_requests"],"additionalProperties":false},"human_feedback":{"type":["object","null"],"properties":{"will_use":{"type":["boolean","null"]},"happy_with_work":{"type":["string","null"],"enum":["positive","neutral","negative",null]},"worked_score":{"type":["integer","null"],"minimum":1,"maximum":5},"source":{"type":"string","enum":["user_review"]}},"required":["will_use","happy_with_work","worked_score"],"additionalProperties":false}},"required":["schema","record_id","revision","scope","tools","work_setup","setup_segments","timing","work_usage","analytics","quality","provenance","human_feedback"],"additionalProperties":false};
  function check(value, rule) {
    if (rule.anyOf) {
      if (!rule.anyOf.some(option => { try { check(value, option); return true; } catch (_) { return false; } })) throw Error('Invalid submission.');
      return;
    }
    if (rule.const !== undefined && value !== rule.const) throw Error('Invalid submission.');
    if (rule.enum && !rule.enum.some(item => item === value)) throw Error('Invalid submission.');
    const types = Array.isArray(rule.type) ? rule.type : rule.type ? [rule.type] : [];
    const matches = type => type === 'null' ? value === null : type === 'object' ? value !== null && typeof value === 'object' && !Array.isArray(value) : type === 'array' ? Array.isArray(value) : type === 'integer' ? Number.isSafeInteger(value) : type === 'number' ? typeof value === 'number' && Number.isFinite(value) : typeof value === type;
    if (types.length && !types.some(matches)) throw Error('Invalid submission.');
    if (value === null) return;
    if (typeof value === 'number' && ((rule.minimum !== undefined && value < rule.minimum) || (rule.maximum !== undefined && value > rule.maximum))) throw Error('Invalid submission.');
    if (typeof value === 'string' && rule.format === 'uuid4' && !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)) throw Error('Invalid submission.');
    if (typeof value === 'string' && rule.format === 'public_version' && !/^[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}(?:-(?:alpha|beta|rc)\.[0-9]{1,4})?$/.test(value)) throw Error('Invalid submission.');
    if (rule.format === 'date') {
      if (typeof value !== 'string' || !/^(?!0000)[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value) || value.length !== 10) throw Error('Invalid submission.');
      const date = new Date(value + 'T00:00:00Z');
      if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== value) throw Error('Invalid submission.');
    }
    if (typeof value === 'string' && ((rule.pattern && !(new RegExp(rule.pattern)).test(value)) || (rule.maxLength !== undefined && value.length > rule.maxLength) || (rule.minLength !== undefined && value.length < rule.minLength))) throw Error('Invalid submission.');
    if (Array.isArray(value)) {
      if (value.length > 100000) throw Error('Invalid submission.');
      if ((rule.maxItems !== undefined && value.length > rule.maxItems) || (rule.minItems !== undefined && value.length < rule.minItems) || (rule.uniqueItems && new Set(value.map(item => JSON.stringify(item))).size !== value.length)) throw Error('Invalid submission.');
      value.forEach(item => check(item, rule.items || {}));
    } else if (typeof value === 'object') {
      for (const key of rule.required || []) if (!Object.hasOwn(value, key)) throw Error('Invalid submission.');
      for (const [key, item] of Object.entries(value)) {
        if (rule.properties && Object.hasOwn(rule.properties, key)) check(item, rule.properties[key]);
        else if (rule.additionalProperties === false) throw Error('Invalid submission.');
        else if (typeof rule.additionalProperties === 'object') check(item, rule.additionalProperties);
      }
    }
  }
  function validate(record) {
    check(record, schema);
    if (record.human_feedback !== null) {
      const answered = ['will_use', 'happy_with_work', 'worked_score'].some(key => record.human_feedback[key] !== null);
      if (answered !== Object.hasOwn(record.human_feedback, 'source')) throw Error('Invalid submission.');
    }
    if (record.quality.input_truncated) throw Error('Incomplete submission.');
    if (record.setup_segments.some((segment, i) => segment.segment !== i + 1)) throw Error('Invalid submission.');
    if (record.tools.counts_complete === true && (Object.values(record.tools.counts).some(value => value === null) || Object.values(record.tools.counts).reduce((a, b) => a + b, 0) !== record.tools.total_calls)) throw Error('Invalid submission.');
    const keys = ['input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens', 'total_tokens'];
    for (const usage of [record.work_usage, record.provenance.evaluation_usage, ...record.setup_segments.map(segment => segment.usage)]) {
      if (usage.missing !== keys.every(key => usage[key] === null) || (usage.cached_input_tokens !== null && usage.input_tokens !== null && usage.cached_input_tokens > usage.input_tokens) || (usage.reasoning_output_tokens !== null && usage.output_tokens !== null && usage.reasoning_output_tokens > usage.output_tokens)) throw Error('Invalid submission.');
    }
    return record;
  }
  function feedback(record, answers, expectedRevision) {
    validate(record);
    if (record.revision !== expectedRevision) throw Error('Submission revision changed. Reopen the current record.');
    const revised = JSON.parse(JSON.stringify(record));
    revised.revision += 1;
    revised.human_feedback = answers;
    validate(revised);
    return revised;
  }
  return {schema, validate, feedback};
})();

window.initBatchReview = async function(root, prefix = '', adapter = null) {
  const readOnly = Boolean(adapter?.readOnly);
  let token;
  const $ = id => root.querySelector('[id="' + id + '"]');
  if (readOnly) $('review').hidden = true;
  let batch;
  let index = 0;
  let current;
  let dirty = false;
  let busy = false;
  let messageCount = 0;
  let activeAdapter = adapter;
  let singleAdapter = adapter && typeof adapter.loadSingleFiles === 'function' ? adapter : null;
  let singleMode = false;
  let restrictedRecords = null;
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
  function restrictedFile(file) {
    return Boolean(restrictedRecords?.has(file) || batch?.restricted_files?.includes(file));
  }
  function legacyFileCount() {
    return batch ? batch.files.filter(file => !restrictedFile(file)).length : 0;
  }
  function availabilityControls(disabled = false) {
    const choice = $('session-analytics-available');
    const all = $('make-all-available');
    const ready = !disabled && !busy && !libraryBusy && !settingsBusy && !availabilityLoading && !adapter && Boolean(batch && availability);
    const record = availability?.files?.find(item => item.filename === batch?.files[index] && item.sha256 === current?.sha256);
    if (choice) choice.disabled = !ready || restrictedFile(batch?.files[index]) || !record?.eligible;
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
    const total = legacyFileCount();
    const restricted = (batch?.files.length || 0) - total;
    const available = availability?.available_count || 0;
    if ($('library-count')) $('library-count').textContent = restricted && !total
      ? `${restricted} ${restricted === 1 ? 'submission' : 'submissions'}`
      : `${available} out of ${total} ${total === 1 ? 'summary' : 'summaries'} available for session analytics`;
    if ($('make-all-available')) $('make-all-available').hidden = Boolean(restricted && !total);
    const global = availability?.global_available_count ?? library?.session_summary_count ?? library?.analytics_count ?? 0;
    if ($('analytics-global-count')) $('analytics-global-count').textContent = (!restricted || total) && global > available ? `Analytics currently includes ${global} summaries across all selected folders.` : '';
    const record = availability?.files?.find(item => item.filename === batch?.files[index] && item.sha256 === current?.sha256);
    if ($('session-analytics-available')) $('session-analytics-available').checked = Boolean(record?.available);
    const choice = $('session-analytics-choice');
    if (choice) choice.hidden = restrictedFile(batch?.files[index]);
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
    if (adapter || !legacyFileCount()) { setLibraryStatus(''); renderAvailability(); return; }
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
      $('save').disabled = readOnly || !current;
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
    restrictedRecords = null;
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
    for (const id of ['submission-details', 'conversation-panel']) $(id).hidden = true;
    $('legacy-details').hidden = false;
    for (const id of ['session-facts', 'automatic-classification', 'automatic-outcomes']) $(id).replaceChildren();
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
      $('save').disabled = readOnly || !current;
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
    if (reviewValidity.has(file)) return reviewValidity.get(file);
    if (restrictedRecords?.has(file)) return Boolean(restrictedRecords.get(file).human_feedback?.source);
    if (restrictedFile(file)) return Boolean(batch.restricted_feedback?.[file]?.source);
    return Boolean(batch?.result.reviews[file]);
  }
  function facts(id, items) {
    const list = $(id);
    list.replaceChildren();
    for (const [label, value] of items) {
      if (value === null || value === undefined || value === '') continue;
      const term = document.createElement('dt');
      term.textContent = label;
      const description = document.createElement('dd');
      description.textContent = value;
      const pair = document.createElement('div');
      pair.append(term, description);
      list.append(pair);
    }
  }
  function displayLabel(value) {
    if (typeof value !== 'string' || !value) return 'Unknown';
    return value[0].toUpperCase() + value.slice(1).replaceAll('_', ' ');
  }
  function renderSubmission(record) {
    const classification = record.analytics.classification;
    const outcomes = record.analytics.outcomes;
    const {scope, timing, tools, work_usage: usage} = record;
    const displayNumber = value => value === null ? null : value.toLocaleString('en', {maximumFractionDigits: 1});
    const displayTiming = (value, unit) => value === null ? 'Unavailable' : `${displayNumber(value)} ${unit}`;
    const setups = [...new Set(record.work_setup.map(({model, reasoning_effort}) => `${model} · ${reasoning_effort} reasoning`))];
    facts('session-facts', [
      ['First work date (Shanghai)', timing.work_start_date ?? 'Unavailable'],
      ['Last work date (Shanghai)', timing.work_date ?? 'Unavailable'],
      ['Elapsed time', displayTiming(timing.elapsed_minutes, 'minutes')],
      ['Time to first token', displayTiming(timing.first_token_ms, 'ms')],
      ['Execution status', displayLabel(scope.execution_status)],
      ['Source coverage', displayLabel(scope.source_coverage)],
      ['Work turns', displayNumber(timing.work_turns)],
      ['Subsequent instructions', displayNumber(timing.subsequent_instructions)],
      ['Tool calls', displayNumber(tools.total_calls)],
      ['Work tokens', usage.total_tokens === null ? null : `${displayNumber(usage.total_tokens)}${usage.partial ? ' (partial)' : ''}`],
      ['Model and reasoning', setups.join(', ')],
    ]);
    facts('automatic-classification', [
      ['Primary category', displayLabel(classification.primary_category)],
      ['Secondary categories', classification.secondary_categories.map(displayLabel).join(', ') || 'None recorded'],
      ['Difficulty', displayLabel(classification.difficulty)],
      ['Multiple objectives', classification.multiple_objectives === null ? 'Unknown' : classification.multiple_objectives ? 'Yes' : 'No'],
    ]);
    facts('automatic-outcomes', [
      ['Acceptance', displayLabel(outcomes.acceptance.label)],
      ['Satisfaction', displayLabel(outcomes.satisfaction.label)],
      ['Task success', displayLabel(outcomes.task_success.label)],
      ['Time to explicit acceptance', record.analytics.signals.explicit_acceptance_delay_minutes === null
        ? null : displayTiming(record.analytics.signals.explicit_acceptance_delay_minutes, 'minutes')],
    ]);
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
  function showSavedReview(saved) {
    const list = $('snapshot-review-values');
    list.replaceChildren();
    list.hidden = !saved;
    if (!saved) return;
    const satisfaction = {positive:'Positive', neutral:'Neutral', negative:'Negative'};
    const {will_use, happy_with_work, worked_score} = saved;
    for (const [question, answer] of [
      ['Will I use this result?', will_use === true ? 'Yes' : will_use === false ? 'No' : 'Unanswered'],
      ['Was I happy with the work?', typeof happy_with_work === 'boolean' ? (happy_with_work ? 'Positive' : 'Negative') : (satisfaction[happy_with_work] || 'Unanswered')],
      ['Did the result actually work?', Number.isInteger(worked_score) && worked_score >= 1 && worked_score <= 5 ? worked_score + ' / 5' : 'Unanswered'],
    ]) {
      const term = document.createElement('dt');
      const value = document.createElement('dd');
      term.textContent = question;
      value.textContent = answer;
      list.append(term, value);
    }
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
      const file = batch.files[position];
      const loaded = restrictedRecords ? {document: restrictedRecords.get(file)} : await api('/api/document/' + encodeURIComponent(file) + '?batch_id=' + encodeURIComponent(batch.batch_id));
      const restricted = loaded.document.schema === 'fbn-session-submission-1';
      if (restricted) window.FBNRestrictedRecords.validate(loaded.document);
      index = position;
      current = loaded;
      dirty = false;
      $('review').reset();
      const document = current.document;
      const description = document.nature?.description || {};
      $('title').textContent = batch.files[index];
      $('meta').textContent = `${current.shared_copy_modified ? 'Shared copy: approved signed URLs removed; human review matched to original source. · ' : ''}${document.configuration?.config || 'Configuration unknown'} · ${document.session?.started_at || document.created_at || 'Date unknown'} · Revision ${document.revision ?? 'unknown'}`;
      $('legacy-details').hidden = restricted;
      $('submission-details').hidden = !restricted;
      $('messages').replaceChildren();
      messageCount = 0;
      const hasMessages = Boolean(document.conversation?.messages?.length);
      $('conversation-panel').hidden = !hasMessages;
      $('more').hidden = !hasMessages;
      if (restricted) {
        $('meta').textContent = `Submission · Revision ${document.revision}`;
        $('request').textContent = '';
        for (const id of ['followups', 'outputs']) $(id).replaceChildren();
        renderSubmission(document);
      } else {
        $('request').textContent = description.initial_request || 'No initial request recorded';
        for (const [id, items] of [['followups', description.subsequent_requests], ['outputs', description.recorded_outputs]]) {
          $(id).replaceChildren();
          (items?.length ? items : ['None recorded']).forEach(item => textBlock($(id), item));
        }
        for (const id of ['session-facts', 'automatic-classification', 'automatic-outcomes']) $(id).replaceChildren();
        if (hasMessages) moreMessages();
      }
      for (const input of root.querySelectorAll('#review input')) input.required = !restricted;
      for (const label of root.querySelectorAll('.restricted-unanswered')) { label.hidden = !restricted; const input = label.querySelector('input'); if (input) { input.disabled = !restricted; input.required = false; } }
      $('raw-heading').textContent = restricted ? 'Submission JSON' : 'Full summary JSON';
      $('save').textContent = restricted ? (restrictedRecords ? 'Apply feedback' : 'Save feedback') : 'Save & next unreviewed →';
      $('export').textContent = restricted ? (restrictedRecords ? 'Download updated submissions' : 'Download this submission') : 'Download review results';
      if (!restrictedRecords) {
        const childFolder = file.includes('/') ? file.slice(0, file.lastIndexOf('/')) : '';
        $('outputpath').textContent = restricted ? `${batch.folder}/${file}`
          : !activeAdapter && childFolder ? `${batch.folder}/${childFolder}/batch-review-result.json` : batch.output;
      }
      $('rawdetails').open = false;
      $('raw').textContent = '';
      $('jump').value = batch.files[index];
      $('position').textContent = `${index + 1} / ${batch.files.length}`;
      $('previous').disabled = index === 0;
      $('next').disabled = index === batch.files.length - 1;
      const saved = restricted ? document.human_feedback : batch.result.reviews[file];
      const valid = restricted ? saved?.source === 'user_review' : saved && saved.source_sha256 === current.sha256;
      reviewValidity.set(batch.files[index], Boolean(valid));
      if (readOnly) {
        showSavedReview(valid ? saved : null);
      } else if (valid || restricted) {
        for (const key of ['will_use', 'happy_with_work', 'worked_score']) {
          const value = key === 'happy_with_work' && typeof saved?.[key] === 'boolean' ? (saved[key] ? 'positive' : 'negative') : (saved?.[key] ?? '');
          const input = $('review').querySelector(`input[name="${key}"][value="${value}"]`);
          if (input) input.checked = true;
        }
      }
      $('status').textContent = readOnly ? (valid ? 'Matching human review · read-only snapshot.' : 'No matching human review in this snapshot.') : restricted ? (valid ? (restrictedRecords ? 'Human feedback loaded. Edits stay in this tab until downloaded.' : 'Saved human feedback loaded. You can change your answers.') : 'No human feedback. Any question may remain unanswered.') : valid ? 'Saved review loaded. You can change your answers.' : saved ? 'Summary changed since your saved review. Please rate it again.' : 'Not reviewed yet.';
      updateProgress();
      renderAvailability();
    } catch (error) {
      $('status').textContent = error.message;
    } finally {
      busy = false;
      $('save').disabled = readOnly || !current;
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
  $('review').onchange = () => { if (readOnly) return; dirty = true; $('status').textContent = 'Unsaved answers'; };
  $('review').onsubmit = async event => {
    event.preventDefault();
    if (readOnly || busy || !current) return;
    busy = true;
    $('save').disabled = true;
    let storedForAnalytics = false;
    try {
      const form = new FormData($('review'));
      if (current.document.schema === 'fbn-session-submission-1') {
        const file = batch.files[index];
        const will = form.get('will_use'), happy = form.get('happy_with_work'), score = form.get('worked_score');
        const fields = {will_use: will === null || will === '' ? null : will === 'true', happy_with_work: happy || null, worked_score: score ? Number(score) : null};
        if (restrictedRecords) {
          const answers = Object.values(fields).some(value => value !== null) ? {source: 'user_review', ...fields} : null;
          const revised = window.FBNRestrictedRecords.feedback(current.document, answers, current.document.revision);
          restrictedRecords.set(file, revised);
          current = {document: revised};
          browserUnsaved = true;
        } else {
          const saved = await post('/api/review', {batch_id: batch.batch_id, file, source_sha256: current.sha256, ...fields});
          window.FBNRestrictedRecords.validate(saved.document);
          current = saved;
          batch.restricted_feedback[file] = saved.document.human_feedback;
        }
        const revised = current.document;
        dirty = false;
        reviewValidity.set(file, revised.human_feedback?.source === 'user_review');
        updateProgress();
        $('meta').textContent = `Submission · Revision ${revised.revision}`;
        $('raw').textContent = $('rawdetails').open ? JSON.stringify(revised, null, 2) : '';
        $('status').textContent = restrictedRecords ? 'Feedback applied in this tab. Download updated submissions to retain it. Automatic analysis was not rerun.' : 'Feedback saved in this submission.';
        return;
      }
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
    if ($('rawdetails').open && current) $('raw').textContent = JSON.stringify(current.document, null, 2);
  };
  $('export').onclick = () => {
    if (readOnly) return;
    if (current?.document.schema === 'fbn-session-submission-1') {
      const records = restrictedRecords ? restrictedRecords.values() : [current.document];
      for (const record of records) {
        window.FBNRestrictedRecords.validate(record);
        const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], {type: 'application/json'}));
        const link = document.createElement('a'); link.href = url;
        link.download = `submission-${record.record_id}.json`; link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      browserUnsaved = false;
      return;
    }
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
    restrictedRecords = null;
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
    reviewValidity = new Map();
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
    await show(Math.max(0, batch.files.findIndex(file => !isReviewed(file))));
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
    const previousRestricted = restrictedRecords;
    try {
      const parsed = [];
      for (const file of files) {
        if (file.size > 16 * 1024 * 1024) throw Error('Selected JSON exceeds the review size limit.');
        let record; try { record = JSON.parse(await file.text()); } catch (_) { throw Error('Selected JSON is invalid.'); }
        parsed.push({file, record});
      }
      if (parsed.some(item => item.record?.schema === 'fbn-session-submission-1')) {
        if (!parsed.every(item => item.record?.schema === 'fbn-session-submission-1')) throw Error('Choose submissions separately from detailed summaries.');
        const records = new Map(); const ids = new Set();
        for (const {record} of parsed) {
          window.FBNRestrictedRecords.validate(record);
          if (ids.has(record.record_id)) throw Error('Choose one revision of each submission.');
          ids.add(record.record_id);
          records.set('submission-' + record.record_id + '.json', JSON.parse(JSON.stringify(record)));
        }
        restrictedRecords = records; activeAdapter = null; singleMode = true; browserUnsaved = false;
        batch = {files: Array.from(records.keys()), result: {reviews: Object.fromEntries(Array.from(records, ([name, record]) => [name, record.human_feedback]))}};
        current = null; dirty = false; availability = null;
        reviewValidity = new Map(); $('jump').replaceChildren();
        for (const name of batch.files) { const option = document.createElement('option'); option.value = name; $('jump').append(option); }
        $('folder').textContent = 'Submissions held in browser memory';
        $('folder-input').value = ''; $('outputpath').textContent = 'Download only; no summary library or sidecar is written.';
        busy = false; await show(0);
        $('single-file-status').textContent = `Loaded ${records.size} ${records.size === 1 ? 'submission' : 'submissions'}.`;
        $('folder-status').textContent = 'Download your submissions to keep any feedback edits.';
        return;
      }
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
      restrictedRecords = previousRestricted;
      $('single-file-status').textContent = 'Could not open summary: ' + error.message;
    } finally {
      busy = false;
      folderControls(false);
      singleControls(false);
      $('save').disabled = readOnly || !current;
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
      $('save').disabled = readOnly || !current;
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
      $('picker-status').textContent = listing.directories.length ? 'Choose a subfolder, or use this folder to load summaries from all its subfolders.' : 'No subfolders. You can use the current folder.';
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
    folder = savedSettings?.default_folder || config.preferred_folder || savedLibrary?.folder || savedLibrary?.library_folder || folder;
    $('folder-input').value = folder || '';
    if (savedSettings?.start_blank) {
      clearLoadedView();
    } else if (savedLibrary && !libraryItems(savedLibrary).length && !savedSettings?.default_folder && !config.preferred_folder) {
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
    if (readOnly) {
      root.querySelectorAll('#review input').forEach(input => { input.disabled = true; });
      for (const selector of ['#summary-settings', '#folder-form', '.single-file-controls', '#make-all-available', '.session-analytics-choice', '#save', '#export', '#outputpath']) root.querySelector(selector)?.setAttribute('hidden', '');
      const explanation = root.querySelector('.review-heading + div'); if (explanation) explanation.textContent = 'Inspect frozen saved summaries and their matching human reviews.';
      const heading = root.querySelector('aside h2'); if (heading) heading.textContent = 'Saved human review';
      $('folder-status').textContent = `${batch?.files.length || 0} frozen summaries. Browse without changing the snapshot.`;
      $('library-count').textContent = `${batch?.files.length || 0} summaries in this snapshot`;
      root.querySelectorAll('aside > p.muted').forEach(element => { element.hidden = true; });
    }
    if (adapter) adapter.attach(installBatch, confirmSwitch);
  }
};
