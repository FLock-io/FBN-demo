import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('review_batch', Path(__file__).resolve().parents[2] / 'scripts/review_batch.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BatchReviewTest(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
