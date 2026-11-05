"""Run an extracted combined bundle independently with fictional worker responses."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from scripts.build_skill import build, archive_files
from tests.task_analytics.test_pipeline import fixture, evidence_draft, assessment_draft

ROOT = Path(__file__).resolve().parents[2]


class CombinedBundleTests(unittest.TestCase):
    def test_bundle_runs_both_stages_without_checkout_or_private_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            archive_path = work / "skill.zip"
            self.assertEqual(build(archive_path=archive_path), [])
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(work / "extracted")
            bundle = work / "extracted/fbn-session-analysis"
            data = fixture()
            first = evidence_draft(data)
            first["narrative"] = {"schema": "fbn-session-narrative-1",
                                  "objective": {"text": "Prepare a fictional usage report", "source_refs": ["m1"]},
                                  "requirements": [], "work": [], "outputs": [], "unresolved_items": []}
            case = work / "fictional-input.json"
            case.write_text(json.dumps({"summary": data, "evidence": first, "assessment": assessment_draft()}))
            code = '''import json,sys
from pathlib import Path
from fbn.session_analysis.config import resolve_profile
from fbn.session_analysis.input import SessionInput
from fbn.session_analysis.output_policy import OutputPolicy
from fbn.session_analysis.workflow import run_session_analysis
case=json.loads(Path(sys.argv[1]).read_text())
profile=resolve_profile()
class Fake:
    identity=profile.identity
    def __init__(self): self.calls=[]
    def call(self,stage,payload,schema):
        self.calls.append(stage)
        if stage=='assessment':
            assert payload['dialogue']['messages'][-1]['text'] == case['summary']['conversation']['messages'][-1]['text']
        return case[stage], {'stage':stage,'usage':{'input_tokens':11,'output_tokens':3,'total_tokens':14},'reported_model':profile.model}
fake=Fake()
result=run_session_analysis(SessionInput(summary=case['summary'],mode='batch'),profile,OutputPolicy(save_submission=False),executor=fake)
assert result.status=='complete',result.as_dict()
assert fake.calls==['evidence','assessment']
assert result.submission['provenance']['evaluator']['model']=='gpt-6-luna'
assert result.submission['provenance']['evaluator']['reasoning_effort']=='medium'
assert result.submission['human_feedback'] is None
assert 'weekly usage report' not in json.dumps(result.as_dict())
print(json.dumps(result.as_dict()))
'''
            env = dict(os.environ, PYTHONPATH=str(bundle / "scripts"), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([sys.executable, "-c", code, str(case)], cwd=work, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(json.loads(result.stdout)["status"], "complete")
            helper = subprocess.run([sys.executable, str(bundle / "scripts/fbn_session_analysis.py"), "--help"],
                                    cwd=work, env=env, capture_output=True, text=True)
            self.assertEqual(helper.returncode, 0, helper.stderr)
            self.assertIn("--save-private-archive", helper.stdout)
            self.assertIn("--no-save-submission", helper.stdout)
            self.assertIn("--submission-root", helper.stdout)
            self.assertIn("--session-name", helper.stdout)
            self.assertEqual(sorted(p.name for p in work.iterdir()), ["extracted", "fictional-input.json", "skill.zip"])
            for path in bundle.rglob("*"):
                self.assertNotIn(path.suffix, (".sqlite3", ".log"))

    def test_package_contains_config_prompts_and_both_launch_paths(self):
        names = archive_files()
        for name in ("SKILL.md", "models.json", "scripts/fbn_session_analysis.py", "scripts/fbn_summary.py",
                     "scripts/fbn_batch_summary.py", "scripts/fbn/session_analysis/skill/models.json",
                     "scripts/fbn/session_analysis/analysis/prompts/evidence.md",
                     "scripts/fbn/session_analysis/transports/memory_codex.py"):
            self.assertIn("fbn-session-analysis/" + name, names)
        self.assertFalse(any("__pycache__" in name for name in names))
        self.assertFalse(any(name.startswith(("fbn-session-analysis/scripts/fbn/task_summary/",
                                             "fbn-session-analysis/scripts/fbn/task_analytics/")) for name in names))
        self.assertEqual(sum(name.endswith("/SKILL.md") for name in names), 1)


if __name__ == "__main__":
    unittest.main()
