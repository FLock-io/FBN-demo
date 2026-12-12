"""Fictional native transcript reader regressions."""
import copy
import json
from pathlib import Path
import unittest
from fbn.session_analysis.capture.antigravity import read_session, AntigravitySessionError, user_text, records


def transcript(*pairs):
    rows = []
    for user, assistant in pairs or [('Build a fictional counter.', 'The counter is complete.')]:
        for kind, source, content in [('USER_INPUT', 'USER_EXPLICIT', user), ('PLANNER_RESPONSE', 'MODEL', assistant)]:
            index = len(rows)
            rows.append({'step_index': index, 'type': kind, 'source': source, 'content': content,
                         'status': 'DONE', 'created_at': '2026-12-12T00:%02d:00Z' % index})
    return rows


def encode(rows):
    return b''.join((json.dumps(row) + '\n').encode() for row in rows)


class AntigravityCaptureTests(unittest.TestCase):
    def test_two_turns_unknown_usage_and_hidden_fields(self):
        rows = transcript(('Build a fictional counter.', 'Built.'), ('Add reset.', 'Reset works.'))
        rows[1].update(thinking='hidden-fictional-marker', model='gemini-3-pro',
                       media=[{'uri': 'fictional-private-marker'}])
        result = read_session(encode(rows), 'abc')
        self.assertEqual(result['usage']['turns'], 2)
        self.assertEqual(result['usage']['user_followups'], 1)
        self.assertTrue(all(v is None for v in result['usage']['resources'].values()))
        self.assertEqual(result['configuration']['harness']['name'], 'antigravity')
        self.assertNotIn('hidden-fictional-marker', json.dumps(result))
        self.assertNotIn('fictional-private-marker', json.dumps(result))

    def test_tool_arguments_and_results_excluded_counts_preserved(self):
        rows = transcript()
        rows[1].update(tool_calls=[{'name': 'run_command', 'args': {'command': 'private-marker'}}])
        rows += [dict(rows[1], step_index=2, type='GENERIC', content='private-result', tool_calls=[]),
                 dict(rows[1], step_index=3, tool_calls=[], content='Complete.', input_tokens=10, output_tokens=5, cache_read_tokens=0)]
        result = read_session(encode(rows), 'abc')
        self.assertEqual(result['usage']['tool_names'], {'shell': 1})
        self.assertEqual(result['usage']['resources']['cached_input_tokens'], 0)
        self.assertEqual(result['usage']['resources']['input_tokens'], 10)
        self.assertNotIn('private-marker', json.dumps(result))
        self.assertNotIn('private-result', json.dumps(result))

    def test_skip_control_turns_keep_discussion(self):
        rows = transcript(('Discuss FBN architecture.', 'One shared engine.'),
                          ('/fbn-session-analysis-antigravity', 'Feedback required.'),
                          ('Skip', 'Saved.'), ('Write documentation about FBN.', 'Written.'))
        result = read_session(encode(rows), 'abc')
        self.assertEqual(result['usage']['turns'], 2)
        self.assertEqual(len(result['conversation']['messages']), 4)

    def test_incomplete_write_and_unfinished_work_defer(self):
        for raw, code in [(encode(transcript())[:-1], 'incomplete_source_line'),
                          (encode(transcript()[:1]), 'unfinished_work')]:
            with self.assertRaises(AntigravitySessionError) as caught:
                read_session(raw, 'abc')
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.status, 'deferred')

    def test_interrupted_turn_is_completed_capture(self):
        rows = transcript()
        rows[1]['status'] = 'CANCELED'
        result = read_session(encode(rows), 'abc')
        self.assertEqual(result['session']['final_status'], 'interrupted')

    def test_mixed_models_missing_tokens_and_measured_zero(self):
        rows = transcript(('Build.', 'Built.'), ('Test.', 'Passed.'))
        rows[1].update(model='gemini-3-pro', input_tokens=0, output_tokens=0)
        rows[3].update(model='gemini-3-flash', input_tokens=12)
        result = read_session(encode(rows), 'abc')
        self.assertEqual(len(result['configuration']['segments']), 2)
        self.assertEqual(result['usage']['resources']['output_tokens'], 0)
        self.assertIsNone(result['usage']['resources']['reasoning_output_tokens'])

    def test_bad_schema_and_duplicate_indexes_rejected(self):
        rows = transcript()
        variants = [dict(rows[0], step_index=True), dict(rows[0], type='session'),
                    dict(rows[0], created_at='bad'), dict(rows[0], tool_calls=[{'args': 'bad'}])]
        for row in variants:
            with self.assertRaises(AntigravitySessionError):
                read_session(encode([row, rows[1]]), 'abc')
        with self.assertRaises(AntigravitySessionError):
            read_session(encode([rows[0], rows[0]]), 'abc')

    def test_cutoff_excludes_invocation_and_preserves_prefix(self):
        rows = transcript(('Build.', 'Built.'), ('Analyse.', 'Analysed.'))
        result = read_session(encode(rows), 'abc', cutoff=1797033720)
        self.assertEqual(result['usage']['turns'], 1)

    def test_truncated_dialogue_defers_but_truncated_tool_output_is_ignored(self):
        rows = transcript()
        rows[0]['truncated_fields'] = ['content']
        with self.assertRaises(AntigravitySessionError) as caught:
            read_session(encode(rows), 'abc')
        self.assertEqual(caught.exception.code, 'incomplete_source_content')
        rows[0].pop('truncated_fields')
        rows.insert(1, dict(rows[0], step_index=1, type='GENERIC', source='MODEL', truncated_fields=['content']))
        rows[2]['step_index'] = 2
        self.assertEqual(read_session(encode(rows), 'abc')['usage']['turns'], 1)

    def test_native_user_envelope_excludes_host_metadata(self):
        rows = transcript()
        rows[0]['content'] = '<USER_REQUEST>\nBuild a fictional counter.\n</USER_REQUEST>\n<ADDITIONAL_METADATA>private-host-marker</ADDITIONAL_METADATA>\n<USER_SETTINGS_CHANGE>private-settings-marker</USER_SETTINGS_CHANGE>'
        result = read_session(encode(rows), 'abc')
        self.assertEqual(user_text(rows[0]), 'Build a fictional counter.')
        self.assertEqual(result['conversation']['messages'][0]['text'], 'Build a fictional counter.')
        self.assertNotIn('private-host-marker', json.dumps(result))
        self.assertNotIn('private-settings-marker', json.dumps(result))
        rows[0]['content'] += 'unexpected tail'
        with self.assertRaises(AntigravitySessionError):
            read_session(encode(rows), 'abc')

    def test_unhashable_metadata_and_unsupported_sources_are_content_free(self):
        for key in ('type', 'status', 'source', 'truncated_fields'):
            for bad in (['private-marker'], {'private-marker': True}, 17):
                if key == 'truncated_fields' and isinstance(bad, list):
                    continue
                rows = transcript()
                rows[0][key] = bad
                with self.assertRaises(AntigravitySessionError) as caught:
                    records(encode(rows))
                self.assertNotIn('private-marker', str(caught.exception))
        rows = transcript()
        rows[0]['source'] = 'SYSTEM'
        with self.assertRaises(AntigravitySessionError):
            records(encode(rows))

    def test_incomplete_control_and_repeated_invocation_are_excluded(self):
        rows = transcript(('Build.', 'Built.'))
        control = transcript(('/fbn-session-analysis-antigravity', 'unused'))[0]
        control['step_index'] = 2
        rows.append(control)
        skip = dict(control, step_index=3, content='Skip')
        rows.append(skip)
        repeated = dict(control, step_index=4, content='Read the fictional host test skill in /temporary/fbn-session-analysis-antigravity/SKILL.md and follow its steps exactly')
        rows.append(repeated)
        self.assertEqual(read_session(encode(rows), 'abc')['usage']['turns'], 1)
        rows += [dict(control, step_index=5, content='Explain the FBN architecture.'),
                 dict(transcript()[1], step_index=6, content='One shared engine.')]
        self.assertEqual(read_session(encode(rows), 'abc')['usage']['turns'], 2)

    def test_actual_host_tool_names(self):
        rows = transcript()
        rows[1].update(tool_calls=[{'name': 'read_file'}, {'name': 'write_file'}, {'name': 'edit_file'}])
        rows.append(dict(rows[1], step_index=2, tool_calls=[]))
        result = read_session(encode(rows), 'abc')
        self.assertEqual(result['usage']['tool_names'], {'read_file': 1, 'write_file': 1, 'apply_patch': 1})

    def test_cache_reads_are_additional_input_and_reasoning_is_unknown(self):
        rows = transcript()
        rows[1].update(input_tokens=10, cache_read_tokens=110, output_tokens=5)
        summary = read_session(encode(rows), 'fictional')
        for item in (summary["usage"], summary["configuration"]["segments"][0]):
            self.assertEqual(item["resources"]["input_tokens"], 120)
            self.assertEqual(item["resources"]["cached_input_tokens"], 110)
            self.assertIsNone(item["resources"]["reasoning_output_tokens"])
            self.assertIsNone(item["resources"]["total_tokens"])

    def test_canceled_host_tool_is_distinct_from_an_unfinished_write(self):
        rows = transcript()
        rows[1].update(tool_calls=[{'name': 'run_command'}])
        rows.append(dict(rows[1], step_index=2, type="GENERIC", status="CANCELED"))
        self.assertEqual(read_session(encode(rows), 'fixture')['session']['final_status'], 'interrupted')

    def test_historical_review_does_not_swallow_new_work(self):
        for work in ('Normally use blue.', 'Yes, implement the changes.', 'No, fix the button.',
                     'Use FBN session analysis to write the new installation guide.',
                     'Run tests for fbn-session-analysis-antigravity.'):
            rows = transcript(('Build.', 'Built.'), ('/fbn-session-analysis-antigravity', 'Saved.'),
                              ('No / Negative / 2', 'Recorded.'), ("Don't upload", "Declined."),
                              (work, 'Updated.'))
            summary = read_session(encode(rows), 'fixture')
            self.assertEqual(summary['usage']['turns'], 2)
            self.assertEqual(summary['conversation']['messages'][2]['text'], work)

    def test_zero_cached_tokens_do_not_imply_zero_input(self):
        rows = transcript()
        rows[1].update(cache_read_tokens=0)
        usage = read_session(encode(rows), 'fixture')['usage']['resources']
        self.assertIsNone(usage['input_tokens'])
        self.assertEqual(usage['cached_input_tokens'], 0)

    def test_truncated_tool_list_is_a_lower_bound(self):
        rows = transcript()
        rows[1].update(tool_calls=[{'name':'run_command'}], truncated_fields=['tool_calls'])
        rows.append(dict(rows[1], step_index=2, tool_calls=[], truncated_fields=[]))
        summary = read_session(encode(rows), 'fictional')
        self.assertEqual(summary['usage']['tool_names'], {'shell': 1})
        self.assertIsNone(summary['usage']['tool_calls'])

    def test_static_fixture(self):
        raw = (Path(__file__).parent / 'fixtures/antigravity/transcript.jsonl').read_bytes()
        self.assertEqual(read_session(raw, 'fixture')['usage']['turns'], 2)
