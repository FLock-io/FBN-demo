from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fbn_session_analytics.feedback import SCHEMA, build_reviewed_feedback, load_reviewed_feedback
from fbn_session_analytics.report import automatic_assessment_status, render


def inventory(identity, digit, configurations):
    return {"input_file": "session-" + identity + ".json", "summary_id": identity, "revision": 1,
            "source_sha256": digit * 64, "configurations": configurations}


def review(item, use=True, happy="positive", score=5):
    return {key: item[key] for key in ("input_file", "summary_id", "revision", "source_sha256")} | {
        "will_use": use, "happy_with_work": happy, "worked_score": score,
        "reviewed_at": "2026-10-29T10:00:00+08:00", "source": "user_review"}


class ReviewedFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.first = inventory("first", "a", [{"model": "work-model", "reasoning_effort": "high"}])
        self.second = inventory("second", "b", [{"model": "work-model", "reasoning_effort": "high"},
                                                {"model": "other-work-model", "reasoning_effort": "low"},
                                                {"model": "work-model", "reasoning_effort": "high"}])
        self.third = inventory("third", "c", [])
        self.inputs = [self.first, self.second, self.third]
        self.manifest = {"selected_input_files": 3, "eligible_inputs": 3,
                         "started_at": "2026-10-29T02:00:00+00:00", "evaluator": {"model": "evaluator-model"},
                         "entries": [{"input_file": x["input_file"], "input_sha256": x["source_sha256"],
                                      "summary_id": x["summary_id"], "revision": x["revision"], "status": "failed"}
                                     for x in self.inputs]}
        self.payload = {"schema": SCHEMA, "inputs": self.inputs,
                        "reviews": [review(self.first), review(self.second, False, "negative", 2)]}

    def test_groups_original_work_configuration_with_overlap_and_missing_review(self):
        result = build_reviewed_feedback(self.manifest, self.payload)
        self.assertEqual(result["overall"]["reviewed_session_summaries"], 2)
        self.assertEqual(result["overall"]["review_coverage"]["denominator"], 3)
        self.assertEqual(result["overall"]["worked_score"]["mean"], 3.5)
        groups = {(x["model"], x["reasoning_effort"]): x for x in result["configurations"]}
        self.assertNotIn(("evaluator-model", "high"), groups)
        self.assertEqual(groups[("work-model", "high")]["session_summaries"], 2)
        self.assertEqual(groups[("other-work-model", "low")]["session_summaries"], 1)
        self.assertEqual(groups[("unknown", "unknown")]["worked_score"]["mean"], None)
        self.assertEqual(result["mixed_configuration_summaries"], 1)
        self.assertEqual(result["unknown_configuration_summaries"], 1)
        self.assertEqual(groups[("work-model", "high")]["will_use"],
                         {"yes": 1, "no": 1, "answered": 2, "unavailable": 0, "yes_fraction": 0.5})

    def test_stale_hash_revision_and_invalid_answers_cannot_become_feedback(self):
        for field, invalid in [("source_sha256", "f" * 64), ("revision", 2), ("worked_score", True),
                               ("happy_with_work", {"positive": True}), ("source", "llm_inference")]:
            with self.subTest(field=field):
                payload = deepcopy(self.payload)
                payload["reviews"][0][field] = invalid
                result = build_reviewed_feedback(self.manifest, payload)
                self.assertEqual(result["overall"]["reviewed_session_summaries"], 1)
                self.assertEqual(result["rejected_review_records"], 1)

    def test_partial_answers_use_separate_denominators_and_duplicate_review_is_not_added(self):
        payload = deepcopy(self.payload)
        partial = review(self.third, None, "neutral", None)
        payload["reviews"] += [partial, review(self.first)]
        result = build_reviewed_feedback(self.manifest, payload)
        self.assertEqual(result["overall"]["reviewed_session_summaries"], 3)
        self.assertEqual(result["overall"]["will_use"]["answered"], 2)
        self.assertEqual(result["overall"]["satisfaction"]["answered"], 3)
        self.assertEqual(result["overall"]["worked_score"]["answered"], 2)
        self.assertEqual(result["duplicate_review_records"], 1)

    def test_missing_feedback_preserves_selected_denominator(self):
        result = build_reviewed_feedback(self.manifest)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["overall"]["session_summaries"], 3)
        self.assertEqual(result["overall"]["worked_score"]["mean"], None)
        self.assertEqual(result["overall"]["will_use"]["yes_fraction"], None)

    def test_report_includes_all_selected_feedback_even_when_all_assessments_fail(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, output = root / "inputs", root / "output"
            source.mkdir()
            output.mkdir()
            (source / "reviewed-feedback.json").write_text(json.dumps(self.payload))
            manifest = dict(self.manifest, input_dir=str(source))
            result = render(output, [], manifest)
            self.assertEqual(result["sessions"], 0)
            self.assertEqual(result["reviewed_feedback"]["overall"]["reviewed_session_summaries"], 2)
            text = (output / "report.html").read_text()
            self.assertIn('id="reviewed-feedback"', text)
            self.assertIn('id="automatic-assessment-status"', text)
            self.assertIn('Automatic assessment status: failed. 0 of 3 selected session summaries completed; 3 failed', text)
            self.assertLess(text.index('id="automatic-assessment-status"'), text.index('id="reviewed-feedback"'))
            self.assertIn("2 out of 3 selected session summaries", text)
            self.assertIn("work-model", text)
            self.assertIn("Captured user feedback", (output / "report.md").read_text())
            data = json.loads((output / "gap-report.json").read_text())
            self.assertEqual(data["coverage"]["reviewed_feedback"]["denominator"], 3)
            self.assertTrue((output / "reviewed-feedback-summary.json").exists())
            with (output / "reviewed-feedback.csv").open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 3)

    def test_automatic_partial_coverage_is_explicit_and_separate_from_reviews(self):
        manifest = deepcopy(self.manifest)
        manifest['selected_input_files'] = 31
        manifest['entries'] = ([{'status': 'complete'}] * 6 + [{'status': 'failed'}] * 25)
        text = automatic_assessment_status([], manifest)
        self.assertIn('Automatic assessment status: partial. 6 of 31 selected session summaries completed; 25 failed', text)
        self.assertIn('Captured user feedback is reported separately', text)

    def test_snapshot_survives_regeneration_and_explicit_refresh_without_model_call(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, output = root / "inputs", root / "output"
            source.mkdir()
            output.mkdir()
            snapshot = source / "reviewed-feedback.json"
            snapshot.write_text(json.dumps(self.payload))
            manifest = dict(self.manifest, input_dir=str(source))
            load_reviewed_feedback(output, manifest)
            snapshot.unlink()
            restored = load_reviewed_feedback(output, manifest)
            self.assertEqual(restored["overall"]["reviewed_session_summaries"], 2)
            current = deepcopy(self.payload)
            current["reviews"] += [review(self.third)]
            refreshed = load_reviewed_feedback(output, manifest, current)
            self.assertEqual(refreshed["overall"]["reviewed_session_summaries"], 3)
            self.assertEqual(load_reviewed_feedback(output, manifest)["overall"]["reviewed_session_summaries"], 3)
            other_run = dict(manifest, started_at="another-run")
            self.assertEqual(load_reviewed_feedback(output, other_run)["overall"]["reviewed_session_summaries"], 0)


if __name__ == "__main__":
    unittest.main()
