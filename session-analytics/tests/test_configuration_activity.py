from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fbn_session_analytics.configuration_activity import build_configuration_activity, extract_work_turn_activity
from fbn_session_analytics.report import activity_sections, update_pilot_activity
from fbn_session_analytics.storage import file_digest


AS_OF = '2026-10-25T20:00:00+08:00'


def summary():
    dates = ['2026-09-01T10:00:00+08:00', '2026-10-24T10:00:00+08:00',
             '2026-10-24T11:00:00+08:00', '2026-10-24T12:00:00+08:00']
    return {'usage': {'turns': 4}, 'configuration': {'segments': [
        {'configuration': {'model': 'example-model', 'effort': effort}, 'turns': 1}
        for effort in ['low', 'high', 'max', 'high']]},
        'conversation': {'messages': [dict(turn=i, timestamp=d) for i, d in enumerate(dates, 1)], 'tool_events': []}}


def record(data, identity='example-session'):
    return {'source': {'summary_id': identity, 'file_sha256': 'example-fingerprint'},
            'work_turn_activity': extract_work_turn_activity(data)}


def row(window, effort, model='example-model'):
    return next(r for r in window['configurations'] if r['model'] == model and r['reasoning_effort'] == effort)


class ConfigurationActivityTests(unittest.TestCase):
    def test_repeated_configuration_counts_turns_but_one_session(self):
        result = build_configuration_activity([record(summary())], AS_OF)
        week, month, two_months = result['windows']
        self.assertEqual(row(week, 'high')['work_turns'], 2)
        self.assertEqual(row(week, 'high')['sessions'], 1)
        self.assertEqual(row(week, 'max')['sessions'], 1)
        self.assertEqual(week['distinct_sessions'], 1)
        self.assertEqual(week['session_configuration_occurrences'], 2)
        self.assertEqual(row(month, 'low')['work_turns'], 0)
        self.assertEqual(two_months['work_turns'], 4)
        self.assertEqual(result['status'], 'complete_for_retained_baseline')

    def test_config_session_membership_deduplicates_only_within_session(self):
        data = summary()
        second = deepcopy(data)
        second['usage']['turns'] = 1
        second['configuration']['segments'] = [{'configuration': {'model': 'example-model', 'effort': 'high'}, 'turns': 1}]
        second['conversation']['messages'] = [{'turn': 1, 'timestamp': '2026-10-24T13:00:00+08:00'}]
        week = build_configuration_activity([record(data), record(second, 'second-session')], AS_OF)['windows'][0]
        self.assertEqual(row(week, 'high')['work_turns'], 3)
        self.assertEqual(row(week, 'high')['sessions'], 2)
        self.assertEqual(week['distinct_sessions'], 2)

    def test_window_uses_turn_clock_not_whole_session_interval(self):
        data = summary()
        data['session'] = {'started_at': '2026-09-01T00:00:00+08:00', 'ended_at': AS_OF}
        week = build_configuration_activity([record(data)], AS_OF)['windows'][0]
        self.assertEqual(week['work_turns'], 3)
        self.assertEqual(row(week, 'low')['sessions'], 0)

    def test_inclusive_boundary_and_future_exclusion_across_offsets(self):
        data = summary()
        cutoff = datetime.fromisoformat(AS_OF) - timedelta(days=7)
        data['conversation']['messages'] = [
            {'turn': 1, 'timestamp': cutoff.isoformat()},
            {'turn': 2, 'timestamp': (cutoff - timedelta(microseconds=1)).isoformat()},
            {'turn': 3, 'timestamp': '2026-10-25T12:00:00Z'},
            {'turn': 4, 'timestamp': '2026-10-25T12:00:00.000001Z'}]
        week = build_configuration_activity([record(data)], AS_OF)['windows'][0]
        self.assertEqual(week['work_turns'], 2)
        self.assertEqual(row(week, 'low')['work_turns'], 1)
        self.assertEqual(row(week, 'max')['work_turns'], 1)
        self.assertEqual(row(week, 'high')['work_turns'], 0)

    def test_missing_turn_does_not_shift_configuration_ordinals(self):
        data = summary()
        data['conversation']['messages'] = [m for m in data['conversation']['messages'] if m['turn'] != 2]
        ledger = extract_work_turn_activity(data)
        self.assertIsNone(ledger['turns'][1]['first_observed_at'])
        self.assertEqual(ledger['turns'][2]['reasoning_effort'], 'max')
        result = build_configuration_activity([record(data)], AS_OF)
        self.assertEqual(result['coverage']['dated_turns'], 3)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(row(result['windows'][0], 'high')['work_turns'], 1)

    def test_segment_mismatch_keeps_configuration_unknown(self):
        data = summary()
        data['configuration']['segments'].pop()
        result = build_configuration_activity([record(data)], AS_OF)
        self.assertEqual(result['coverage']['known_configuration_turns'], 0)
        self.assertEqual(result['windows'][0]['configurations'], [
            {'model': 'unknown', 'reasoning_effort': 'unknown', 'work_turns': 3, 'sessions': 1}])
        self.assertEqual(result['status'], 'partial')

    def test_unrecorded_turn_total_is_unavailable_rather_than_zero(self):
        data = summary()
        data['usage'].pop('turns')
        data['configuration']['segments'] = []
        result = build_configuration_activity([record(data)], AS_OF)
        self.assertIsNone(result['coverage']['recorded_turns'])
        self.assertEqual(result['coverage']['recovered_turns'], 4)
        self.assertEqual(result['windows'][0]['work_turns'], 3)
        self.assertEqual(result['status'], 'partial')

    def test_missing_effort_does_not_inherit_a_neighboring_effort(self):
        data = summary()
        data['configuration']['segments'][1]['configuration']['effort'] = None
        week = build_configuration_activity([record(data)], AS_OF)['windows'][0]
        self.assertEqual(row(week, 'unknown')['work_turns'], 1)
        self.assertEqual(row(week, 'high')['work_turns'], 1)

    def test_message_count_and_tool_count_do_not_increase_work_turns(self):
        data = summary()
        data['conversation']['messages'] *= 3
        data['conversation']['tool_events'] = [{'turn': 2, 'timestamp': '2026-10-24T10:05:00+08:00'}] * 20
        week = build_configuration_activity([record(data)], AS_OF)['windows'][0]
        self.assertEqual(week['work_turns'], 3)

    def test_tool_clock_is_used_only_when_message_clock_is_absent(self):
        data = summary()
        data['conversation']['messages'][1]['timestamp'] = None
        data['conversation']['tool_events'] = [{'turn': 2, 'timestamp': '2026-10-24T10:05:00+08:00'}]
        ledger = extract_work_turn_activity(data)
        self.assertEqual(ledger['turns'][1]['timestamp_basis'], 'first_retained_tool_event')
        self.assertEqual(build_configuration_activity([record(data)], AS_OF)['windows'][0]['work_turns'], 3)

    def test_rolling_days_preserve_elapsed_hours_across_daylight_saving(self):
        week = build_configuration_activity([], '2026-11-02T12:00:00-05:00', 'America/New_York')['windows'][0]
        delta = datetime.fromisoformat(week['end_inclusive']) - datetime.fromisoformat(week['start_inclusive'])
        self.assertEqual(delta.total_seconds(), 7 * 24 * 60 * 60)

    def test_naive_endpoint_and_duplicate_session_are_rejected(self):
        with self.assertRaises(ValueError):
            build_configuration_activity([], '2026-10-25T20:00:00')
        with self.assertRaises(ValueError):
            build_configuration_activity([record(summary()), record(summary())], AS_OF)

    def test_legacy_records_read_verified_metadata_without_model_calls(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'source.json'
            path.write_text(json.dumps(summary()))
            saved = {'source': {'path': str(path), 'file_sha256': file_digest(path), 'summary_id': 'example-session'},
                     'resources': {'turns': 4}}
            self.assertEqual(build_configuration_activity([saved], AS_OF)['windows'][0]['work_turns'], 3)
            path.write_text('{}')
            result = build_configuration_activity([saved], AS_OF)
            self.assertEqual(result['status'], 'partial')
            self.assertEqual(result['coverage']['sessions_with_issues'], 1)
            self.assertEqual(result['windows'][0]['work_turns'], 0)

    def test_pilot_top_section_is_replaced_on_repeat_render(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / 'pilot-review.md'
            path.write_text('# Pilot\n\n## Glossary\n\n- Session: one conversation.\n\n## What was completed\n\nOriginal notes.\n')
            lines, html = activity_sections(build_configuration_activity([record(summary())], AS_OF))
            update_pilot_activity(directory, lines)
            update_pilot_activity(directory, lines)
            content = path.read_text()
            self.assertEqual(content.count('## Model and reasoning activity'), 1)
            self.assertEqual(content.count('- Work turn:'), 1)
            self.assertLess(content.index('## Model and reasoning activity'), content.index('## What was completed'))
            self.assertIn('Original notes.', content)
            self.assertIn('id="configuration-activity"', html)


if __name__ == '__main__':
    unittest.main()
