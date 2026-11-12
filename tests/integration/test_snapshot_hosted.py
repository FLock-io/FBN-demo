import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts.build_hosted import build
from scripts import stage_snapshot
from scripts.export_snapshot import export_restricted_snapshot
from fbn.dashboard.submissions import FOLDER
from fbn.session_analysis.library import SessionLibrary
from fbn.session_analysis.submission import build_submission
from tests.session_analysis.test_submission import sample
from unittest.mock import patch


class SnapshotBuildTest(unittest.TestCase):
    def test_build_copies_only_selected_files_and_rejects_changed_summary(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            export = root / 'export'
            (export / 'summaries').mkdir(parents=True)
            document = b'{"schema":"fictional"}'
            digest = hashlib.sha256(document).hexdigest()
            (export / 'summaries' / (digest + '.json')).write_bytes(document)
            index = {'files':['fictional.json'], 'reviews':{}, 'documents':{'fictional.json':{'path':f'summaries/{digest}.json','sha256':digest}}}
            for name, data in [('index',index),('manifest',{'exported_at':'2026-10-29T00:00:00Z'}),('analytics',{}),('dashboard',{})]:
                (export / (name + '.json')).write_text(json.dumps(data))
            (export / 'private-auth.json').write_text('{"secret":"fictional"}')
            for invalid in [export, root, export / "summaries"]:
                with self.assertRaisesRegex(ValueError, 'output'):
                    build(export, invalid)
            output = root / 'public'
            build(export, output)
            self.assertFalse((output / 'api').exists())
            self.assertFalse((output / 'hosted.js').exists())
            self.assertFalse((output / 'snapshot/private-auth.json').exists())
            self.assertEqual((output / 'snapshot/summaries' / (digest + '.json')).read_bytes(),document)
            self.assertIn('/snapshot.js', (output / 'index.html').read_text())
            (export / 'summaries' / (digest + '.json')).write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash'):
                build(export, output)

    def test_restricted_export_and_build_exclude_private_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp)
            batch = local / FOLDER
            batch.mkdir()
            record = build_submission(*sample())
            record['timing']['work_date'] = '2026-11-06'
            (batch / 'private-source-label.json').write_text(json.dumps(record))
            (local / 'raw-conversation.jsonl').write_text('private')
            export = local / 'hosted-snapshots/export'
            manifest = export_restricted_snapshot(export, local_root=local)
            self.assertEqual(manifest['counts'], {'summaries': 1})
            self.assertEqual(json.loads((export / 'submissions.json').read_text())['sessions'],
                             [{'label': 'Session 001', 'record': record}])
            output = local / 'public'
            build(export, output)
            paths = {path.relative_to(output / 'snapshot').as_posix()
                     for path in (output / 'snapshot').rglob('*') if path.is_file()}
            self.assertEqual(paths, {'manifest.json'} | set(manifest['files']))
            self.assertIn('<script src="/snapshot.js" data-restricted="true"></script>',
                          (output / 'index.html').read_text())
            (export / 'submissions.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'hash'):
                build(export, output)

    def test_restricted_export_uses_nested_configured_summaries_with_no_separate_analysis(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp)
            dated = local / FOLDER
            dated.mkdir()
            (dated / 'ignored.json').write_text(json.dumps(build_submission(*sample())))
            selected = local / 'private-folder'
            nested = selected / 'private-subfolder' / 'batch'
            nested.mkdir(parents=True)
            record = build_submission(*sample())
            (nested / 'private-filename.json').write_text(json.dumps(record))
            library = SessionLibrary(library_root=local / 'task-summary-library')
            library.save_settings({'default_folder': str(selected)})

            export = local / 'hosted-snapshots/export'
            manifest = export_restricted_snapshot(export, local_root=local)
            output = local / 'public'
            build(export, output)

            self.assertEqual(manifest['counts'], {'summaries': 1})
            raw = (output / 'snapshot/submissions.json').read_text()
            data = json.loads(raw)
            self.assertEqual(data['folder'], 'Selected summaries')
            self.assertEqual(data['sessions'], [{'label': 'Session 001', 'record': record}])
            self.assertEqual(data['sessions'][0]['record']['analytics']['classification']['primary_category'], 'coding')
            for private_name in ('private-folder', 'private-subfolder', 'private-filename'):
                self.assertNotIn(private_name, raw)
            self.assertFalse((output / 'snapshot/analytics.json').exists())

    def test_stage_is_static_only_and_rejects_existing_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            export = root / 'data/local/hosted-snapshots/export'
            (export / 'summaries').mkdir(parents=True)
            document = b'{"schema":"fictional"}'
            digest = hashlib.sha256(document).hexdigest()
            (export / 'summaries' / (digest + '.json')).write_bytes(document)
            index = {'files':['fixture.json'], 'reviews':{}, 'documents':{'fixture.json':{'path':f'summaries/{digest}.json','sha256':digest}}}
            for name, data in [('index',index),('manifest',{}),('analytics',{}),('dashboard',{})]:
                (export / (name + '.json')).write_text(json.dumps(data))
            (root / '.vercel').mkdir()
            (root / '.vercel/project.json').write_text(json.dumps({'projectId':'fictional','orgId':'fictional','unrelated':'not copied'}))
            target = root / 'data/local/hosted-snapshots/stage'
            with patch.object(stage_snapshot, 'ROOT', root):
                stage_snapshot.stage(export, target)
                with self.assertRaises(ValueError):
                    stage_snapshot.stage(export, target)
            output = target / '.vercel/output'
            self.assertFalse((output / 'functions').exists())
            self.assertEqual(json.loads((target / '.vercel/project.json').read_text()), {'projectId':'fictional','orgId':'fictional'})
            self.assertEqual(json.loads((output / 'config.json').read_text())['routes'][0]['status'], 404)
            self.assertTrue((output / 'static/snapshot/index.json').is_file())
