"""Saved-snapshot recovery preserves prior evidence, usage and reviewed answers."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

from fbn.session_analysis.summary.batch import session_share_projection
from fbn.session_analysis.summary.reextract import reextract_session
from tests.task_summary import test_batch_summary as fixtures


class ReextractTests(unittest.TestCase):
    setUp = fixtures.BatchTests.setUp
    tearDown = fixtures.BatchTests.tearDown
    source = fixtures.BatchTests.source
    run_batch = fixtures.BatchTests.run_batch
    records = fixtures.BatchTests.records

    def test_saved_snapshot_reextraction_preserves_usage_feedback_and_old_bytes(self):
        self.source(rows=fixtures.turn('work', 'Build a skill.') + fixtures.turn('followup', 'Please fix the dates.', minute=3, amount=20))
        self.run_batch()
        record = self.records()[0]
        # A legacy saved snapshot retained a plugin list as its first user record.
        context = copy.deepcopy(record['conversation']['messages'][0])
        context.update(text='<recommended_plugins>Fake connector list</recommended_plugins>', message_key='legacy-context', ref='legacy')
        record['conversation']['messages'].insert(0, context)
        record['conversation']['classification_method'] = 'rules-v1'
        record['conversation']['coverage']['user_instructions'] += 1
        record['nature']['description']['initial_request'] = context['text']
        record['nature']['followups'][0].update(reviewed_label='clarification', reviewed_source='user')
        record['feedback']['experience_score'] = 8
        before = copy.deepcopy(record)
        updated = reextract_session(record)
        self.assertEqual(record, before)
        self.assertEqual(updated['revision'], record['revision'] + 1)
        self.assertEqual(updated['nature']['description']['initial_request'], 'Build a skill.')
        self.assertEqual(updated['nature']['description']['subsequent_requests'], ['Please fix the dates.'])
        self.assertEqual(updated['nature']['followups'][0]['reviewed_label'], 'clarification')
        self.assertEqual(updated['usage']['resources'], record['usage']['resources'])
        self.assertEqual(updated['configuration'], record['configuration'])
        self.assertEqual(updated['feedback'], record['feedback'])
        self.assertEqual(updated['conversation']['messages'][0]['message_key'], record['conversation']['messages'][1]['message_key'])
        self.assertNotIn('Fake connector', json.dumps(updated))
        self.assertFalse(updated['capture']['reextraction']['original_source_refreshed'])
        self.assertNotIn('extraction_records', json.dumps(session_share_projection(updated)))

    def test_no_genuine_instruction_leaves_initial_request_unknown(self):
        self.source()
        self.run_batch()
        record = self.records()[0]
        record['conversation']['messages'][0]['text'] = '<skill>Unclosed host context'
        updated = reextract_session(record)
        self.assertIsNone(updated['nature']['description']['initial_request'])
        self.assertEqual(updated['nature']['description']['subsequent_requests'], [])
        self.assertEqual(updated['conversation']['coverage']['uncertain_user_records'], 1)

    def test_script_leaves_input_intact_without_archive_and_rerun_does_not_add_revision(self):
        self.source()
        self.run_batch()
        script = Path(__file__).resolve().parents[2]/'scripts/reextract_sessions.py'
        spec = importlib.util.spec_from_file_location('reextract_script', script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        target = self.root/'reextracted'
        old_path = next(self.out.glob('session-*.json'))
        raw = old_path.read_bytes()
        result = module.run(self.out, target)
        self.assertEqual(result['results'][0]['status'], 'updated')
        self.assertEqual(old_path.read_bytes(), raw)
        self.assertFalse((target/'prior-revisions').exists())
        self.assertEqual(module.run(self.out, target)['results'][0]['status'], 'unchanged')
        self.assertEqual(json.loads((target/old_path.name).read_text())['revision'], 2)
        self.assertEqual((target/old_path.name).stat().st_mode & 0o777, 0o600)
        # An output from the earlier policy is compacted even if its source is unchanged.
        saved = target/old_path.name
        legacy = json.loads(saved.read_text())
        legacy['conversation'].pop('content_policy')
        legacy['conversation']['tool_events'] = [{'detail': {'stdout': 'done', 'aggregated_output': 'done',
            'result': {'type': 'image', 'data': 'RERUN_IMAGE_BYTES'}}}]
        saved.write_text(json.dumps(legacy))
        self.assertEqual(module.run(self.out, target)['results'][0]['status'], 'compacted')
        self.assertNotIn('RERUN_IMAGE_BYTES', saved.read_text())
        self.assertEqual(json.loads(saved.read_text())['revision'], 2)
        self.assertEqual(module.run(self.out, target)['results'][0]['status'], 'unchanged')
        self.assertEqual(old_path.read_bytes(), raw)
        self.assertFalse((target/'prior-revisions').exists())
        with self.assertRaises(ValueError):
            module.run(self.out, self.out/'overlap')

    def test_reextraction_compacts_legacy_tool_events_without_losing_usage(self):
        self.source()
        self.run_batch()
        record = self.records()[0]
        record['conversation']['tool_events'] = [{'ref': 'e1', 'turn': 1, 'detail': {
            'stdout': 'passed', 'aggregated_output': 'passed',
            'result': {'content': [{'type': 'image', 'data': 'LEGACY_BYTES', 'mimeType': 'image/png'}]}}}]
        before = copy.deepcopy(record)
        updated = reextract_session(record)
        self.assertEqual(record, before)
        self.assertEqual(updated['usage']['resources'], record['usage']['resources'])
        self.assertNotIn('LEGACY_BYTES', json.dumps(updated))
        detail = updated['conversation']['tool_events'][0]['detail']
        self.assertEqual(detail['stdout'], 'passed')
        self.assertEqual(detail['output_aliases'], {'aggregated_output': 'stdout'})
        self.assertNotIn('aggregated_output', detail)


if __name__ == '__main__':
    unittest.main()
