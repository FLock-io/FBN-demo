import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

from fbn.session_analysis import review
from fbn.session_analysis.submission import attach_feedback, build_submission, validate_submission
from tests.session_analysis.test_submission import sample as submission_sample

spec = importlib.util.spec_from_file_location('review_batch', Path(__file__).resolve().parents[2] / 'scripts/review_batch.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BatchReviewTest(unittest.TestCase):
    def test_recursive_batch_opens_and_updates_an_opencode_submission(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            path = root / 'tools' / 'OpenCode #1' / 'session.json'
            path.parent.mkdir(parents=True)
            record = build_submission(*submission_sample())
            setup = dict(harness='opencode', provider='opencode-go',
                         model='anthropic/claude-sonnet-4.6', variant='high')
            for item in record['work_setup']:
                item.update(setup)
            for segment in record['setup_segments']:
                segment['setup'].update(setup)
            record['provenance']['evaluator'].update(harness='opencode-go', model='deepseek-v4.1-flash',
                transport='opencode-go-chat', reasoning_effort_source='requested')
            path.write_text(json.dumps(record))
            (root / 'shortcut').symlink_to(path.parent, target_is_directory=True)
            (root / 'shortcut.json').symlink_to(path)

            service = module.ReviewService(default_folder=root)
            batch = service.get('/api/batch')
            name = 'tools/OpenCode #1/session.json'
            self.assertEqual(batch['files'], [name])
            self.assertEqual(batch['restricted_files'], [name])
            route = '/api/document/' + quote(name, safe='')
            loaded = service.get(route)
            self.assertEqual(loaded['document'], record)
            saved = service.post('/api/review', dict(batch_id=batch['batch_id'], file=name,
                source_sha256=loaded['sha256'], will_use=True, happy_with_work=None, worked_score=4))
            self.assertEqual(saved['document']['revision'], record['revision'] + 1)
            self.assertEqual(saved['document'], json.loads(path.read_bytes()))
            self.assertFalse(list(root.rglob('batch-review-result.json')))

            # A parent switched to a symlink after registration is not a valid source.
            moved = path.parent.with_name('moved')
            path.parent.rename(moved)
            path.parent.symlink_to(moved, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'missing or changed'):
                service.get(route)

    def test_persistence_validation_and_source_integrity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'session-test.json'
            original = json.dumps({'schema': 'fbn-session-summary-1', 'summary_id': 'test', 'revision': 1})
            path.write_text(original)
            (Path(folder) / 'comparison.json').write_text('{}')
            batch = module.Batch(folder)
            self.assertEqual(list(batch.files), ['session-test.json'])
            payload = dict(file=path.name, source_sha256=batch.document(path.name)[1], will_use=False, happy_with_work="positive", worked_score=3)
            batch.save(payload)
            self.assertFalse(module.Batch(folder).read_reviews()['reviews'][path.name]['will_use'])
            self.assertEqual(path.read_text(), original)
            for bad in [0, 6, True, 2.5, '3']:
                with self.assertRaises(ValueError):
                    batch.save(dict(payload, worked_score=bad))
            with self.assertRaises(ValueError):
                batch.save(dict(payload, will_use='yes'))
            for sentiment in ('positive', 'neutral', 'negative'):
                batch.save(dict(payload, happy_with_work=sentiment))
                self.assertEqual(module.Batch(folder).read_reviews()['reviews'][path.name]['happy_with_work'], sentiment)
            for invalid in (True, False, None, 'yes'):
                with self.assertRaises(ValueError):
                    batch.save(dict(payload, happy_with_work=invalid))
            path.write_text(original + '\n')
            with self.assertRaises(ValueError):
                batch.save(payload)
            self.assertEqual(batch.read_reviews()['reviews'][path.name]['worked_score'], 3)
            batch.output.write_text('broken')
            with self.assertRaises(ValueError):
                batch.save(dict(payload, source_sha256=batch.document(path.name)[1]))

    def test_mixed_folder_loads_restricted_feedback_and_saves_it_in_place(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'submission.json'
            initial = attach_feedback(build_submission(*submission_sample()), {
                'will_use': True, 'happy_with_work': 'positive', 'worked_score': 5,
            })
            path.write_text(json.dumps(initial))
            legacy = root / 'session-test.json'
            legacy_original = json.dumps({'schema': 'fbn-session-summary-1', 'summary_id': 'test', 'revision': 1})
            legacy.write_text(legacy_original)
            (root / 'invalid-submission.json').write_text(json.dumps(dict(initial, conversation={})))
            (root / 'batch-status.json').write_text('{}')

            service = module.ReviewService(default_folder=root)
            config = service.get('/api/config')
            self.assertEqual(config['preferred_folder'], str(root))
            batch = service.get('/api/batch')
            self.assertEqual(batch['files'], [legacy.name, path.name])
            self.assertEqual(batch['restricted_files'], [path.name])
            self.assertEqual(batch['restricted_feedback'], {path.name: initial['human_feedback']})
            batch_id = batch['batch_id']
            loaded = service.get(f'/api/document/{path.name}?batch_id={batch_id}')
            self.assertEqual(loaded['document'], initial)
            self.assertEqual(service.get('/api/document/' + legacy.name)['document'], json.loads(legacy_original))

            payload = dict(batch_id=batch_id, file=path.name, source_sha256=loaded['sha256'],
                           will_use=False, happy_with_work=None, worked_score=2)
            for bad in (dict(payload, will_use=0), dict(payload, worked_score=True)):
                with self.assertRaises(ValueError):
                    service.post('/api/review', bad)
            with self.assertRaises(ValueError):
                service.post('/api/review', {key: value for key, value in payload.items() if key != 'worked_score'})
            self.assertEqual(json.loads(path.read_bytes()), initial)
            saved = service.post('/api/review', payload)
            updated = saved['document']
            self.assertEqual(validate_submission(json.loads(path.read_bytes())), updated)
            self.assertEqual(updated['revision'], initial['revision'] + 1)
            self.assertEqual(updated['human_feedback'], dict(will_use=False, happy_with_work=None, worked_score=2, source='user_review'))
            self.assertEqual({k: v for k, v in updated.items() if k not in {'revision', 'human_feedback'}},
                             {k: v for k, v in initial.items() if k not in {'revision', 'human_feedback'}})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse((root / 'batch-review-result.json').exists())
            self.assertEqual(service.get('/api/batch')['restricted_feedback'], {path.name: updated['human_feedback']})
            with self.assertRaisesRegex(ValueError, 'summary changed'):
                service.post('/api/review', payload)
            self.assertEqual(service.post('/api/review', dict(payload, source_sha256=saved['sha256'])), saved)

            legacy_doc = service.get('/api/document/' + legacy.name)
            review = service.post('/api/review', dict(payload, file=legacy.name, source_sha256=legacy_doc['sha256'],
                                                       happy_with_work='neutral'))
            self.assertEqual(list(review['reviews']), [legacy.name])
            self.assertEqual(legacy.read_text(), legacy_original)
            self.assertEqual(json.loads(path.read_bytes()), updated)

    def test_explicit_standalone_folder_defaults_to_the_registered_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            record = build_submission(*submission_sample())
            (root / 'submission.json').write_text(json.dumps(record))
            service = module.ReviewService(module.Batch(root))
            self.assertEqual(service.get('/api/config')['default_folder'], str(root.resolve()))
            self.assertEqual(service.get('/api/batch')['restricted_feedback'], {'submission.json': None})

    def test_restricted_save_rejects_a_competing_write_before_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'submission.json'
            original = build_submission(*submission_sample())
            path.write_text(json.dumps(original))
            batch = module.Batch(folder)
            loaded_hash = batch.document(path.name)[1]
            concurrent = attach_feedback(original, {'will_use': True, 'happy_with_work': 'neutral', 'worked_score': 4})
            publish = review.atomic_write_json

            def competing_write(*args, **kwargs):
                path.write_text(json.dumps(concurrent))
                return publish(*args, **kwargs)

            with patch.object(review, 'atomic_write_json', side_effect=competing_write):
                with self.assertRaisesRegex(ValueError, 'summary changed'):
                    batch.save(dict(file=path.name, source_sha256=loaded_hash,
                                    will_use=False, happy_with_work='negative', worked_score=2))
            self.assertEqual(json.loads(path.read_bytes()), concurrent)


if __name__ == '__main__':
    unittest.main()
