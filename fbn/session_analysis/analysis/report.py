"""Standalone report artifacts; no demo-page code or application database."""
from collections import Counter
from datetime import datetime
from io import StringIO
from pathlib import Path
import csv
import html
import json
import statistics

from fbn.session_analysis.analysis.storage import now, write_json, write_text
from fbn.session_analysis.analysis.configuration_activity import build_configuration_activity
from fbn.session_analysis.analysis.feedback import build_reviewed_feedback, load_reviewed_feedback

VIEWS = [
    ("01 Task Atlas", ["Category and reported-configuration session groups", "7/30/60-day work-turn and configuration session counts", "Acceptance and correction indicators with coverage"],
     ["Reviewed task boundaries and calibrated difficulty", "Comparable cohorts and attribution for mixed configurations", "Actual manual repair effort"]),
    ("02 Interaction Lens", ["Exact quotes and source-linked reaction timeline", "Correction, refinement, clarification and additional-requirement labels"],
     ["Independent intent annotation", "Missing original context, attachment contents, and later reactions", "Manual work outside the transcript"]),
    ("03 Value Frontier", ["Recorded token totals, elapsed intervals and outcome signals", "Acceptance delay when a compatible explicit statement exists"],
     ["Individual task price and actual spend", "Human active and repair time", "Complete usage across hidden retries and delegated work"]),
    ("04 Comparison Lab", ["Descriptive comparisons by category and reported configuration", "Visible sample sizes and unknown outcomes"],
     ["Paired or comparable tasks and controlled tools/instructions", "Recorded reasons for model switches", "Causal attribution and representative sample size"]),
    ("05 Enrichment Companion", ["Batch annotations and local evidence cards", "A separate machine-readable session projection", "Source-matched user feedback, where captured"],
     ["Live dashboard integration", "Complete review coverage", "Adapter to the existing saved-task application"]),
    ("06 Community Experience", ["Detected personal process appraisals", "Separate captured personal ratings and willingness to use"],
     ["Multiple participants and respondent counts", "Representative community coverage"]),
]


def ratio(count, total):
    return {"numerator": count, "denominator": total, "fraction": count / total if total else None}


def build_indicators(records, manifest, as_of=None, timezone='Asia/Shanghai', reviewed_feedback=None):
    n = len(records)
    current_events = [[e for e in r['events'] if e['target_scope'] == 'current_session' and e['evidence_ids']]
                      for r in records]
    followup_refs = [{e['message_ref'] for e in r['events']} for r in records]
    own_followups = sum(len({q['source_ref'] for q in r['evidence']
                             if q['source_ref'] in refs and q['speaker_context'] == 'own_user_statement'})
                        for r, refs in zip(records, followup_refs))
    embedded_followups = sum(len({q['source_ref'] for q in r['evidence']
                                  if q['source_ref'] in refs and q['speaker_context'] == 'quoted_or_embedded'} -
                                 {q['source_ref'] for q in r['evidence']
                                  if q['source_ref'] in refs and q['speaker_context'] == 'own_user_statement'})
                             for r, refs in zip(records, followup_refs))
    explicit_accepted = [r for r in records if r["assessment"]["acceptance"]["label"] == "accepted"
                         and r["assessment"]["acceptance"]["basis"] == "explicit_user_statement"]
    known_acceptance = [r for r in records if r["assessment"]["acceptance"]["label"] != "unknown"]
    known_satisfaction = [r for r in records if r["assessment"]["satisfaction"]["label"] != "unknown"]
    explicit_satisfaction = [r for r in known_satisfaction if r["assessment"]["satisfaction"]["basis"] == "explicit_user_statement"]
    negative = [r for r in explicit_satisfaction if r["assessment"]["satisfaction"]["label"] == "negative"]
    iteration = [r for r in records if r["assessment"]["iteration"]["ever_requested"] is True]
    corrections = [r for r in records if r["signals"]["correction_message_lower_bound"] > 0]
    exact_corrections = [r["signals"]["correction_message_lower_bound"] for r in records
                         if r["signals"]["correction_count_complete_for_retained_messages"]]
    delay = [r["signals"]["explicit_acceptance_delay_minutes"] for r in records
             if r["signals"]["explicit_acceptance_delay_minutes"] is not None]
    labels = {name: dict(Counter(r["assessment"][name]["label"] for r in records))
              for name in ("acceptance", "satisfaction", "task_success")}
    basis = {name: dict(Counter(r["assessment"][name]["basis"] for r in records)) for name in labels}
    reasons = {name: dict(Counter(reason for r in records for reason in r["assessment"][name]["unknown_reasons"])) for name in labels}
    rejected = sum(len(r["quality"]["rejected_evidence"]) for r in records)
    valid = sum(r["quality"]["validated_evidence_count"] for r in records)
    return {
        "schema": "fbn-session-indicators-1", "generated_at": now(), "unit": "session",
        "data_origins": dict(Counter(r["data_origin"] for r in records)),
        "participant_scope": "one personal baseline; no community denominator",
        "processing_coverage": ratio(n, manifest["eligible_inputs"]),
        "input_files": manifest["selected_input_files"], "sessions": n,
        "failures": sum(e["status"] == "failed" for e in manifest["entries"]),
        "deferred": sum(e["status"] == "deferred" for e in manifest["entries"]),
        "category_mix": dict(Counter(r["classification"]["primary_category"] for r in records)),
        "configuration_activity": build_configuration_activity(records, as_of, timezone),
        "reviewed_feedback": reviewed_feedback if reviewed_feedback is not None else build_reviewed_feedback(manifest),
        "multiple_objectives": dict(Counter(str(r["scope"]["multiple_objectives"]) for r in records)),
        "label_distributions": labels, "basis_distributions": basis, "unknown_reasons": reasons,
        "evaluator_execution": {"mode": manifest.get("execution_mode", "separate_model_jobs"),
                                "evaluator": manifest.get("evaluator", {}),
                                "usage": manifest.get("evaluator_usage", {})},
        "explicit_acceptance_detected": ratio(len(explicit_accepted), n),
        "sessions_with_scoped_acceptance_signals": ratio(sum(any('acceptance' in e['event_types'] for e in events)
                                                            for events in current_events), n),
        "acceptance_assessment_coverage": ratio(len(known_acceptance), n),
        "satisfaction_assessment_coverage": ratio(len(known_satisfaction), n),
        "explicit_negative_satisfaction": ratio(len(negative), n),
        "negative_among_explicit_satisfaction": ratio(len(negative), len(explicit_satisfaction)),
        "negative_experience_detected": ratio(sum(r["signals"]["negative_experience_detected"] for r in records), n),
        "inferred_negative_satisfaction": ratio(sum(r['assessment']['satisfaction']['label'] == 'negative'
                                                   and r['assessment']['satisfaction']['basis'] == 'contextual_inference'
                                                   for r in records), n),
        "iteration_requested": ratio(len(iteration), n),
        "iteration_observation": dict(Counter('requested' if r['assessment']['iteration']['ever_requested'] is True
                                               else 'no_request_observed' if r['assessment']['iteration']['ever_requested'] is False
                                               else 'unknown' for r in records)),
        "iteration_state": dict(Counter(r["assessment"]["iteration"]["latest_state"] for r in records)),
        "iteration_kinds": dict(Counter(kind for r in iteration for kind in r["assessment"]["iteration"]["kinds"])),
        "sessions_with_observed_corrections": ratio(len(corrections), n),
        "observed_corrective_messages": sum(r["signals"]["correction_message_lower_bound"] for r in records),
        "substantive_followup_messages": sum(r["signals"]["substantive_followup_messages"] for r in records),
        "followup_evidence_coverage": {"retained_user_role_messages": sum(r['signals']['substantive_followup_messages'] for r in records),
                                       "with_own_user_evidence": own_followups,
                                       "embedded_context_only": embedded_followups},
        "followup_intents": dict(Counter(intent for events in current_events for e in events for intent in set(e['intents']))),
        "scoped_reaction_events": dict(Counter(event_type for events in current_events for e in events for event_type in set(e['event_types']))),
        "unknown_intent_messages": sum(r["signals"]["unknown_intent_messages"] for r in records),
        "median_corrections_among_complete_retained_classifications": statistics.median(exact_corrections) if exact_corrections else None,
        "complete_correction_classification_coverage": ratio(len(exact_corrections), n),
        "acceptance_after_observed_corrections": ratio(sum(r["signals"]["acceptance_after_observed_corrections"] is True for r in explicit_accepted), len(explicit_accepted)),
        "acceptance_with_at_most_one_observed_correction": ratio(sum(r["signals"]["correction_count_complete_for_retained_messages"] and r["signals"]["correction_message_lower_bound"] <= 1 for r in explicit_accepted), n),
        "explicit_acceptance_delay": {"known_sessions": len(delay), "median_minutes": statistics.median(delay) if delay else None},
        "quoted_evidence": {"validated": valid, "rejected": rejected, "validation_fraction": valid / (valid + rejected) if valid + rejected else None},
        "downgraded_claims": sum(len(r["quality"]["downgraded_claims"]) for r in records),
        "resource_context": {"recorded_tokens": sum(r["resources"].get("resources", {}).get("total_tokens") or 0 for r in records),
                             "token_coverage": dict(Counter(r["resources"].get("resource_coverage", {}).get("status", "unknown") for r in records)),
                             "sessions_with_task_cost": sum(r["resources"].get("cost") is not None for r in records),
                             "sessions_with_elapsed_interval": sum(r["session_interval"].get("elapsed_minutes") is not None for r in records),
                             "mixed_or_unknown_configurations": sum(r["dashboard_eligibility"]["configuration_cohort"] != "single_reported_configuration" for r in records)},
        "attachment_coverage": {"references": sum(r['quality']['attachment_references'] for r in records),
                                 "sessions_with_references": sum(r['quality']['attachment_references'] > 0 for r in records),
                                 "contents_inspected": False},
        "limitations": ["All labels are automatic and unreviewed.", "Unknown labels remain in session-share denominators.",
                        "Exact quote validation is not a measurement of label accuracy.",
                        "Scoped acceptance signals can describe earlier results; they do not accept the latest session result.",
                        "Follow-up intent counts can overlap; retained user-role messages may include embedded context.",
                        "Correction counts describe retained messages, not human repair time.",
                        "Captured-work usage excludes evaluator usage; no actual spend is established."],
    }


def activity_sections(activity):
    """One compact table, with work-turn and distinct-session counts in each cell."""
    windows = activity['windows']
    by_window = [{(r['model'], r['reasoning_effort']): r for r in w['configurations']} for w in windows]
    pairs = sorted(by_window[-1], key=lambda pair: (-by_window[-1][pair]['work_turns'], pair))
    headers = ['Model + reasoning effort'] + ['Last %s days' % w['days'] for w in windows]
    cells = [[model + ' · ' + effort] + ['%s / %s' % (rows[(model, effort)]['work_turns'], rows[(model, effort)]['sessions'])
                                       for rows in by_window] for model, effort in pairs]
    cells.append(['Total turns / distinct sessions'] + ['%s / %s' % (w['work_turns'], w['distinct_sessions']) for w in windows])
    note = ('Each cell shows work turns / distinct sessions. A session counts once per configuration used in the window; '
            'mixed sessions count under each configuration, so row session counts overlap. Only the %s saved baseline sessions are included.' % activity['coverage']['sessions'])
    clock = 'As of %s (%s). Rolling 7, 30 and 60 elapsed days; turns are dated by their first retained message, with tool timestamps used only when no message clock exists.' % (activity['as_of'], activity['timezone'])
    coverage = ('Recorded turns: %s; recovered: %s; dated: %s; known model/effort: %s. Status: %s. Source histories remain partial.' %
                (activity['coverage']['recorded_turns'] if activity['coverage']['recorded_turns'] is not None else 'unavailable', activity['coverage']['recovered_turns'], activity['coverage']['dated_turns'],
                 activity['coverage']['known_configuration_turns'], activity['status']))
    if activity['status'] == 'partial':
        coverage += ' Counts may be lower bounds where timestamps are missing; unknown configurations remain separate.'
    lines = ['## Model and reasoning activity', '', clock, '', note, '',
             '| ' + ' | '.join(headers) + ' |', '|---|' + '---:|' * len(windows)]
    lines += ['| ' + ' | '.join(html.escape(cell).replace('|', '&#124;').replace('\n', ' ').replace('[', '&#91;').replace(']', '&#93;') for cell in row) + ' |' for row in cells]
    lines += ['', coverage, '', 'Window boundaries:', '']
    lines += ['- Last %s days: %s to %s.' % (w['days'], w['start_inclusive'], w['end_inclusive']) for w in windows]
    lines += ['', '[Structured configuration counts](configuration-activity.json) · [Configuration counts CSV](configuration-activity.csv)', '']
    table = '<tr>' + ''.join('<th>%s</th>' % html.escape(h) for h in headers) + '</tr>'
    table += ''.join('<tr>' + ''.join('<td>%s</td>' % html.escape(cell) for cell in row) + '</tr>' for row in cells)
    section = '<section id="configuration-activity"><h2>Model and reasoning activity</h2><p>%s</p><p>%s</p><div class="table"><table>%s</table></div><p class="note">%s</p></section>' % (html.escape(clock), html.escape(note), table, html.escape(coverage))
    return lines, section


def reviewed_feedback_sections(feedback):
    """Render captured user answers with their own denominators and attribution limits."""
    overall = feedback['overall']
    note = ('%s out of %s selected session summaries have source-matched user feedback. '
            'This includes reviewed inputs whose automatic assessment failed. '
            'Groups describe the original work configuration, not the evaluator model.' %
            (overall['reviewed_session_summaries'], overall['session_summaries']))
    overlap = ('A session with multiple recorded model/reasoning combinations counts once in each combination; '
               'rows overlap and do not attribute the session outcome to a particular model. '
               'Missing configuration values remain unknown. User answers stay separate from model-inferred labels.')
    headers = ['Work model + reasoning', 'Reviewed / selected', 'Will use: yes / answered',
               'Satisfaction: positive / neutral / negative', 'Worked score: mean / 5 (answers)']
    def cells(item, label):
        mean = item['worked_score']['mean']
        return [label, '%s / %s' % (item['reviewed_session_summaries'], item['session_summaries']),
                '%s / %s' % (item['will_use']['yes'], item['will_use']['answered']),
                '%s / %s / %s' % tuple(item['satisfaction'][key] for key in ('positive', 'neutral', 'negative')),
                ('%.2f / 5 (%s)' % (mean, item['worked_score']['answered'])) if mean is not None else 'Unavailable (0)']
    rows = [cells(item, item['model'] + ' · ' + item['reasoning_effort']) for item in feedback['configurations']]
    rows.append(cells(overall, 'Overall (unique selected summaries)'))
    def markdown(value):
        return html.escape(str(value)).replace('|', '&#124;').replace('\n', ' ').replace('[', '&#91;').replace(']', '&#93;')
    lines = ['## Captured user feedback by work configuration', '', note, '', overlap, '',
             '| ' + ' | '.join(headers) + ' |', '|---|---:|---:|---|---:|']
    lines += ['| ' + ' | '.join(markdown(value) for value in row) + ' |' for row in rows]
    lines += ['', 'Worked-score distributions, answer coverage and unavailable counts are preserved in '
              '[reviewed-feedback-summary.json](reviewed-feedback-summary.json) and '
              '[reviewed-feedback.csv](reviewed-feedback.csv). A missing answer is not a negative answer or a zero score.', '']
    if feedback['rejected_review_records'] or feedback['source_stale_or_mismatched_count']:
        lines += ['Stale, mismatched or invalid reviews are excluded: %s source mismatches; %s rejected review records.' %
                  (feedback['source_stale_or_mismatched_count'], feedback['rejected_review_records']), '']
    table = '<tr>' + ''.join('<th>%s</th>' % html.escape(value) for value in headers) + '</tr>'
    table += ''.join('<tr>' + ''.join('<td>%s</td>' % html.escape(str(value)) for value in row) + '</tr>' for row in rows)
    section = ('<section id="reviewed-feedback"><h2>Captured user feedback by work configuration</h2>'
               '<p>%s</p><p class="note">%s</p><div class="table"><table>%s</table></div>'
               '<p class="note">Missing answers stay unavailable. Averages summarize user-entered 1–5 ratings; '
               'they are not independently verified correctness scores. Full distributions and answer coverage: '
               '<a href="reviewed-feedback-summary.json">JSON</a> · <a href="reviewed-feedback.csv">CSV</a>.</p></section>' %
               (html.escape(note), html.escape(overlap), table))
    return lines, section


def automatic_assessment_status(records, manifest):
    """Keep model-processing coverage visibly separate from captured human reviews."""
    entries = manifest.get('entries', [])
    counts = Counter(entry.get('status') for entry in entries)
    selected = manifest.get('selected_input_files', len(entries))
    completed = counts['complete'] if entries else len(records)
    failed, deferred, pending, excluded = (counts[key] for key in ('failed', 'deferred', 'pending', 'excluded'))
    status = ('not started' if not selected else 'running' if pending else
              'completed' if completed == selected - excluded and not failed and not deferred else
              'partial' if completed else 'failed')
    return ('Automatic assessment status: %s. %s of %s selected session summaries completed; '
            '%s failed; %s deferred; %s pending; %s excluded. '
            'Captured user feedback is reported separately below.' %
            (status, completed, selected, failed, deferred, pending, excluded))


def update_pilot_activity(directory, lines):
    path = directory / 'pilot-review.md'
    if not path.exists():
        return
    content = path.read_text(encoding="utf-8")
    start, end = '<!-- configuration-activity:start -->', '<!-- configuration-activity:end -->'
    block = start + '\n' + '\n'.join(lines) + '\n' + end + '\n\n'
    if start in content and end in content:
        left, rest = content.split(start, 1)
        _, right = rest.split(end, 1)
        content = left + block + right.lstrip('\n')
    else:
        glossary = content.find('## Glossary')
        insertion = content.find('\n## ', glossary + len('## Glossary')) if glossary >= 0 else -1
        if insertion < 0:
            insertion = len(content)
        content = content[:insertion].rstrip() + '\n\n' + block + content[insertion:].lstrip('\n')
    if '- Work turn:' not in content:
        content = content.replace('## Glossary\n', '## Glossary\n\n- Work turn: one recorded parent assistant work cycle, potentially containing many messages and tool calls.\n- Configuration: a reported model and reasoning effort pair.\n- Window: a rolling elapsed period ending at the displayed analysis time.\n', 1)
    write_text(path, content)


def render(directory, records, manifest, as_of=None, timezone='Asia/Shanghai', reviewed_feedback=None):
    directory = Path(directory)
    feedback = load_reviewed_feedback(directory, manifest, reviewed_feedback)
    indicators = build_indicators(records, manifest, as_of, timezone, feedback)
    assessment_status = automatic_assessment_status(records, manifest)
    assessment_status_html = '<p id="automatic-assessment-status" role="status"><strong>%s</strong></p>' % html.escape(assessment_status)
    feedback_lines, feedback_html = reviewed_feedback_sections(feedback)
    write_json(directory / 'reviewed-feedback-summary.json', feedback)
    feedback_csv = StringIO()
    fieldnames = ['model', 'reasoning_effort', 'session_summaries', 'reviewed_session_summaries',
                  'will_use_yes', 'will_use_no', 'will_use_answered', 'satisfaction_positive',
                  'satisfaction_neutral', 'satisfaction_negative', 'satisfaction_answered',
                  'worked_score_mean', 'worked_score_answered', 'worked_score_1', 'worked_score_2',
                  'worked_score_3', 'worked_score_4', 'worked_score_5']
    writer = csv.DictWriter(feedback_csv, fieldnames=fieldnames)
    writer.writeheader()
    for item in feedback['configurations']:
        row = {key: item[key] for key in ('model', 'reasoning_effort', 'session_summaries', 'reviewed_session_summaries')}
        row.update({('will_use_' + key): item['will_use'][key] for key in ('yes', 'no', 'answered')})
        row.update({('satisfaction_' + key): item['satisfaction'][key] for key in ('positive', 'neutral', 'negative', 'answered')})
        row.update(worked_score_mean=item['worked_score']['mean'], worked_score_answered=item['worked_score']['answered'])
        row.update({('worked_score_' + str(score)): item['worked_score']['distribution'][str(score)] for score in range(1, 6)})
        writer.writerow({key: "'" + value if isinstance(value, str) and value.startswith(('=', '+', '-', '@')) else value
                         for key, value in row.items()})
    write_text(directory / 'reviewed-feedback.csv', feedback_csv.getvalue())
    activity = indicators['configuration_activity']
    activity_lines, activity_html = activity_sections(activity)
    write_json(directory / 'configuration-activity.json', activity)
    activity_csv = StringIO()
    writer = csv.DictWriter(activity_csv, fieldnames=['as_of', 'timezone', 'days', 'start_inclusive', 'model', 'reasoning_effort', 'work_turns', 'sessions'])
    writer.writeheader()
    for window in activity['windows']:
        for config in window['configurations']:
            entry = dict(config, as_of=activity['as_of'], timezone=activity['timezone'], days=window['days'], start_inclusive=window['start_inclusive'])
            writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@')) else v for k, v in entry.items()})
    write_text(directory / 'configuration-activity.csv', activity_csv.getvalue())
    update_pilot_activity(directory, activity_lines)
    rows = []
    for r in records:
        rows.append({"summary_id": r["source"]["summary_id"], "revision": r["source"]["revision"],
                     "source_sha256": r["source"]["file_sha256"], "objective": r["classification"]["objective"],
                     "category": r["classification"]["primary_category"], "multiple_objectives": r["scope"]["multiple_objectives"],
                     "configuration": r["configuration"].get("config", "unknown"),
                     "configuration_cohort": r["dashboard_eligibility"]["configuration_cohort"],
                     "acceptance": r["assessment"]["acceptance"]["label"], "acceptance_basis": r["assessment"]["acceptance"]["basis"],
                     "satisfaction": r["assessment"]["satisfaction"]["label"], "satisfaction_basis": r["assessment"]["satisfaction"]["basis"],
                     "task_success": r["assessment"]["task_success"]["label"],
                     "scoped_acceptance_signal": any('acceptance' in e['event_types'] and e['target_scope'] == 'current_session'
                                                       and e['evidence_ids'] for e in r['events']),
                     "scoped_success_reports": r['signals']['success_report_events'],
                     "iteration_requested": r["assessment"]["iteration"]["ever_requested"],
                     "iteration_state": r["assessment"]["iteration"]["latest_state"],
                     "observed_corrections": r["signals"]["correction_message_lower_bound"],
                     "unknown_intents": r["signals"]["unknown_intent_messages"],
                     "reviewed": False, "evidence_file": "analysis-" + r["source"]["summary_id"] + ".json"})
    gap_report = {"schema": "fbn-session-dashboard-gaps-1", "unit": "session", "sessions": len(records),
                  "views": [{"view": name, "available": available, "remaining": remaining} for name, available, remaining in VIEWS],
                  "coverage": {"acceptance": indicators["acceptance_assessment_coverage"],
                               "satisfaction": indicators["satisfaction_assessment_coverage"],
                               "task_cost": ratio(indicators["resource_context"]["sessions_with_task_cost"], len(records)),
                               "reviewed_feedback": feedback['overall']['review_coverage'], "human_repair_time": ratio(0, len(records)),
                               "community_population": None},
                  "reviewed_feedback_scope": "All selected session summaries, including failed automatic assessments; other coverage fields describe successful automatic records.",
                  "integration": "Separate session projection generated; existing skill, demo and companion database are untouched."}
    write_json(directory / "indicators.json", indicators)
    write_json(directory / "gap-report.json", gap_report)
    write_json(directory / "dashboard-sessions.json", {"schema": "fbn-observatory-session-analytics-1", "reviewed": False, "unit": "session", "sessions": rows,
                                                        "reviewed_feedback_summary": feedback})
    table = StringIO()
    if rows:
        writer = csv.DictWriter(table, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for k, v in row.items()})
    write_text(directory / "sessions.csv", table.getvalue())
    metrics = [("Latest-result explicit acceptance", indicators["explicit_acceptance_detected"]),
               ("Earlier or scoped acceptance signals", indicators["sessions_with_scoped_acceptance_signals"]),
               ("Iteration requested", indicators["iteration_requested"]),
               ("Sessions with observed corrections", indicators["sessions_with_observed_corrections"]),
               ("Explicit negative process feedback", indicators["negative_experience_detected"]),
               ("Inferred negative satisfaction", indicators["inferred_negative_satisfaction"])]
    def display(value):
        return "%s/%s%s" % (value["numerator"], value["denominator"], " (%.1f%%)" % (100 * value["fraction"]) if value["fraction"] is not None else " (unavailable)")
    dataset = "Fictional test dataset" if records and all(r["data_origin"] == "fictional" for r in records) else "Personal saved-session baseline"
    session_review = manifest.get('execution_mode') == 'conceptual_review_in_current_codex_session'
    method = ('Two logical passes were performed in the current Codex conversation, using the session-reported '
              'gpt-6.1-sol model with high reasoning requested. These were not independent model jobs. '
              'Per-stage token usage, cost and served-model identity are not independently attested.' if session_review else
              'Evidence extraction and assessment were performed as separate model stages; see run-manifest.json for settings and usage.')
    lines = ["# Session analytics results", "", "**" + assessment_status + "**", "", "## Glossary", "",
             "- Session: one retained conversation, potentially containing multiple tasks.",
             "- Work turn: one recorded parent assistant work cycle; configuration: a reported model and reasoning effort pair.",
             "- Window: a rolling elapsed period ending at the displayed analysis time.",
             "- Acceptance / satisfaction: willingness to use a result / appraisal of assistance.",
             "- Observed correction: a corrective user message in the retained snapshot.",
             "- Unknown: evidence does not support a judgment. All model labels are unreviewed.", "",
             "- User review: answers explicitly saved by the user, kept separate from automatic interpretations.", "",
             *activity_lines, *feedback_lines, "## Method", "", method, "",
             "## Indicators", "", "Analyzed %s/%s eligible sessions. %s; source histories are partial." % (len(records), manifest["eligible_inputs"], dataset), "",
             "| Indicator | Count |", "|---|---:|"]
    lines += ["| %s | %s |" % (name, display(value)) for name, value in metrics]
    lines += ["", "Observed corrective messages: **%s**. Retained user-role follow-ups: **%s**, including **%s** with own-user evidence and **%s** containing only embedded context; **%s** have unresolved intent/scope." % (indicators["observed_corrective_messages"], indicators["substantive_followup_messages"], indicators['followup_evidence_coverage']['with_own_user_evidence'], indicators['followup_evidence_coverage']['embedded_context_only'], indicators["unknown_intent_messages"]),
              "", "Iteration observation: " + json.dumps(indicators['iteration_observation']) + ". A recorded response does not close the request on the user's behalf.",
              "", "Scoped event tags: " + json.dumps(indicators['scoped_reaction_events']) + ". These can refer to earlier versions or narrow checks.",
              "", "## Categories and outcome labels", "", "```json", json.dumps({"categories": indicators["category_mix"], "outcomes": indicators["label_distributions"]}, ensure_ascii=False, indent=2), "```", "",
              "## Remaining dashboard gaps", "", "| View | Available | Remaining |", "|---|---|---|"]
    for name, available, remaining in VIEWS:
        lines.append("| %s | %s | %s |" % (name, "; ".join(available), "; ".join(remaining)))
    lines += ["", "## Session rows", "", "| Session | Category | Acceptance | Satisfaction | Iteration | Corrections |", "|---|---|---|---|---|---:|"]
    for row in rows:
        title = html.escape(row["objective"]).replace("|", "&#124;").replace("\n", " ").replace("[", "&#91;").replace("]", "&#93;")
        lines.append("| [%s](%s) | %s | %s | %s | %s | %s |" % (title, row["evidence_file"], row["category"], row["acceptance"], row["satisfaction"], row["iteration_state"], row["observed_corrections"]))
    lines += ["", "## Interpretation limits", ""] + ["- " + s for s in indicators["limitations"]]
    lines += ["", "The original captured token total is %s; its coverage flags are retained. Evaluator usage is recorded separately in run-manifest.json. No financial cost, human repair duration, or community rating is inferred." % indicators["resource_context"]["recorded_tokens"], ""]
    write_text(directory / "report.md", "\n".join(lines))
    e = html.escape
    cards = "".join('<article><strong>%s</strong><p>%s</p></article>' % (e(display(value)), e(name)) for name, value in metrics)
    details = []
    for r, row in zip(records, rows):
        quotes = "".join('<blockquote><p>%s</p><small>%s · %s · %s</small></blockquote>' %
                         (e(q["quote"]), e(q["role"]), e(q["source_ref"]), e(q["id"])) for q in r["evidence"])
        details.append('<details><summary>%s <span>%s · acceptance %s · satisfaction %s · %s observed corrections</span></summary>%s<pre>%s</pre></details>' %
                       (e(row["objective"]), e(row["category"]), e(row["acceptance"]), e(row["satisfaction"]), row["observed_corrections"],
                        quotes, e(json.dumps(r["assessment"], ensure_ascii=False, indent=2))))
    gaps = "".join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % (e(name), e("; ".join(available)), e("; ".join(remaining))) for name, available, remaining in VIEWS)
    outcomes = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' %
                       (e(name), e(json.dumps(indicators['label_distributions'][name])),
                        e(json.dumps(indicators['basis_distributions'][name])))
                       for name in ('acceptance', 'satisfaction', 'task_success'))
    document = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>Session analytics results</title>
<style>body{font:16px/1.55 system-ui;background:#f5f6f2;color:#20382e;margin:0;padding:32px;max-width:1250px;margin:auto}h1{font-size:32px}small,summary span{display:block;color:#5b685e}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}article,details{background:white;border:1px solid #dce2d9;border-radius:10px;padding:18px}article strong{font-size:27px}article p{margin:5px 0}details{margin:12px 0}summary{cursor:pointer;font-weight:600}blockquote{border-left:3px solid #42816a;margin:20px 0;padding-left:16px}pre{overflow:auto;white-space:pre-wrap;font-size:12px}table{width:100%%;border-collapse:collapse;background:white}td,th{text-align:left;padding:14px;border-bottom:1px solid #dce2d9;vertical-align:top}.table{overflow:auto}th{background:#eaf0e8}p.note{color:#5b685e}</style>
<h1>Session analytics results</h1>%s<p class="note">%s. Automatic, unreviewed labels. Source histories are partial. Expand a session to inspect exact evidence.</p><p class="note">%s</p>
<div class="cards">%s</div><h2>Outcome evidence coverage</h2><p>Unknown means the retained evidence does not establish an outcome. A zero detected-acceptance count is not a rejection rate.</p><div class="table"><table><tr><th>Dimension</th><th>Labels</th><th>Evidence basis</th></tr>%s</table></div><h2>Work categories</h2><pre>%s</pre><h2>Remaining dashboard gaps</h2><div class="table"><table><tr><th>View</th><th>Available</th><th>Remaining</th></tr>%s</table></div><h2>Sessions and evidence</h2>%s
<p class="note">Acceptance means willingness to use a result; satisfaction describes assistance. Scoped signals may describe an earlier version; they do not accept the latest result. Corrections are recorded user messages, not repair minutes. Unknown is a valid evidence limit. No demo application or existing feedback store is modified.</p></html>''' % (assessment_status_html + activity_html + feedback_html, e(dataset), e(method), cards, outcomes, e(json.dumps(indicators["category_mix"], indent=2)), gaps, "".join(details))
    write_text(directory / "report.html", document)
    return indicators
