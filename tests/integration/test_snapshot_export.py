import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fbn.dashboard.captured_tasks import Engine
from fbn.session_analysis.service import SessionAnalyticsService
from fbn.session_analysis.analysis.pipeline import run_batch
from tests.task_analytics.test_pipeline import fixture, FixtureJudge
from scripts.export_snapshot import export_snapshot, digest, REPLACEMENT, transform


class SnapshotExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.local = self.root / 'data/local'
        self.service = SessionAnalyticsService(root=Path.cwd(), local_root=self.local)
        self.data = fixture()
        self.raw = json.dumps(self.data).encode()
        self.service.library.add([{'name': 'fictional.json', 'content': self.raw.decode()}])
        self.item = self.service.library.list()['session_summary_files'][0]
        self.service.library.record_user_review({
            'summary_id': self.item['summary_id'], 'revision': self.item['revision'], 'source_sha256': self.item['sha256'],
            'will_use': True, 'happy_with_work': 'positive', 'worked_score': 4, 'reviewed_at': '2026-10-29T09:00:00+08:00'})
        inputs = self.service.library.snapshot(self.local / 'inputs')
        self.output = self.service._default_output_dir()
        run_batch(inputs, self.output, FixtureJudge(self.data))
        engine = Engine(self.local, codex_home=self.root / 'none', helper='/no-helper')
        states = json.loads(Path('data/fixtures/demo.json').read_text())
        with engine.connect() as db:
            for i, state in enumerate(states):
                db.execute('INSERT INTO files VALUES (?,?)', ('fictional-%s' % i, json.dumps({'state': state, 'offset': 1})))
        self.destination = self.local / 'hosted-snapshots/example'

    def tearDown(self):
        self.temp.cleanup()

    def export(self, destination=None, **kwargs):
        return export_snapshot(destination or self.destination, root=Path.cwd(), local_root=self.local,
                               exported_at='2026-10-29T01:00:00+00:00', start='2026-01-01', end='2026-12-31', **kwargs)

    def test_full_export_preserves_sources_reviews_and_separate_inputs(self):
        source = self.service.library.sessions_root / self.item['id']
        original = source.read_bytes()
        manifest = self.export()
        self.assertEqual(manifest['counts']['summaries'], 1)
        self.assertEqual(manifest['counts']['matched_reviews'], 1)
        self.assertEqual(manifest['counts']['analyzed_sessions'], 1)
        self.assertGreater(manifest['counts']['captured_tasks'], 1)
        index = json.loads((self.destination / 'index.json').read_text())
        record = index['documents'][self.item['id']]
        self.assertEqual((self.destination / record['path']).read_bytes(), original)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(index['reviews'][self.item['id']]['source_sha256'], digest(original))
        latest = json.loads((self.destination / 'analytics.json').read_text())
        self.assertEqual(latest['sessions'][0]['review']['happy_with_work'], 'positive')
        self.assertEqual(latest['sessions'][0]['assessment']['satisfaction']['label'], 'negative')
        self.assertFalse(any(path.suffix in {'.sqlite3', '.db', '.jsonl'} for path in self.destination.rglob('*')))
        for name, item in manifest['files'].items():
            self.assertEqual(digest((self.destination / name).read_bytes()), item['sha256'])
        other = self.local / 'hosted-snapshots/repeat'
        again = self.export(other)
        self.assertEqual(manifest, again)
        self.assertEqual((self.destination / 'manifest.json').read_bytes(), (other / 'manifest.json').read_bytes())

    def test_unapproved_signed_url_blocks_output_without_logging_value(self):
        path = self.service.library.sessions_root / self.item['id']
        document = json.loads(path.read_text())
        document['private'] = 'https://example.blob.core.windows.net/a?sv=1&se=2030&sig=fictional-signature'
        path.write_text(json.dumps(document))
        with self.assertRaisesRegex(ValueError, 'Sharing blocked') as caught:
            self.export()
        self.assertNotIn('fictional-signature', str(caught.exception))
        self.assertFalse(self.destination.exists())

    def test_changed_sources_fail_before_saving(self):
        from scripts import export_snapshot as module
        original = module.captured_projection
        def changed(*args):
            result = original(*args)
            (self.output / 'run-manifest.json').write_text('{}')
            return result
        with patch.object(module, 'captured_projection', side_effect=changed):
            with self.assertRaisesRegex(ValueError, 'Sources changed'):
                self.export()
        self.assertFalse(self.destination.exists())

    def test_authorized_export_maps_shared_hash_and_preserves_original_review(self):
        source = self.service.library.sessions_root / self.item['id']
        document = json.loads(source.read_text())
        url = 'https://fictional.oaiusercontent.com/a?sv=1&se=2030&sig=fictional'
        document['conversation']['tool_events'] = [{'text': 'before ' + url + ' after ' + url}]
        raw = json.dumps(document).encode()
        source.write_bytes(raw)
        self.service.library.record_user_review({
            'summary_id': self.item['summary_id'], 'revision': self.item['revision'], 'source_sha256': digest(raw),
            'will_use': True, 'happy_with_work': 'positive', 'worked_score': 4, 'reviewed_at': '2026-10-29T10:00:00+08:00'})
        config = self.local / 'redactions.json'
        config.write_text(json.dumps({'rules': [{'filename': self.item['id'], 'source_sha256': digest(raw),
            'provider': 'azure', 'pointers': ['/conversation/tool_events/0/text'],
            'pointer_occurrences': {'/conversation/tool_events/0/text': 2},
            'replacement': REPLACEMENT, 'expected_occurrences': 2, 'expected_unique_urls': 1}]}))
        manifest = self.export(redaction_config=config)
        index = json.loads((self.destination / 'index.json').read_text())
        item = index['documents'][self.item['id']]
        self.assertEqual(index['reviews'][self.item['id']]['source_sha256'], digest(raw))
        self.assertEqual(item['source_sha256'], digest(raw))
        self.assertNotEqual(item['sha256'], item['source_sha256'])
        self.assertEqual(source.read_bytes(), raw)
        shared = json.loads((self.destination / item['path']).read_bytes())
        expected = json.loads(raw)
        expected['conversation']['tool_events'][0]['text'] = 'before ' + REPLACEMENT + ' after ' + REPLACEMENT
        self.assertEqual(shared, expected)
        self.assertEqual(manifest['counts']['redacted_fields'], 1)
        self.assertEqual(manifest['counts']['redacted_url_occurrences'], 2)

    def test_missing_analysis_and_unsafe_output_fail(self):
        with self.assertRaises(ValueError):
            self.export(self.root / 'public')
        (self.output / 'run-manifest.json').unlink()
        with self.assertRaisesRegex(ValueError, 'analytics'):
            self.export()

    def test_pinned_exact_redactions_preserve_every_other_field(self):
        url = 'https://fictional.blob.core.windows.net/a?sv=1&se=2030&sig=fictional'
        document = {'unchanged': {'content': 'substantive evidence'}, 'tools': [{'url': url}, {'url': url}]}
        raw = json.dumps(document).encode()
        rule = {'filename': 'fictional.json', 'source_sha256': digest(raw), 'provider': 'azure',
                'pointers': ['/tools/0/url', '/tools/1/url'], 'replacement': REPLACEMENT,
                'expected_occurrences': 2, 'expected_unique_urls': 1}
        shared, audit = transform(raw, 'fictional.json', [rule])
        expected = json.loads(raw)
        for item in expected['tools']:
            item['url'] = REPLACEMENT
        self.assertEqual(json.loads(shared), expected)
        self.assertEqual(audit[0]['occurrences'], 2)
        self.assertNotEqual(digest(shared), digest(raw))
        with self.assertRaisesRegex(ValueError, 'hash'):
            transform(raw + b' ', 'fictional.json', [rule])
        rule['pointers'][1] = '/tools/0/url'
        with self.assertRaises(ValueError):
            transform(raw, 'fictional.json', [rule])


if __name__ == '__main__':
    unittest.main()
