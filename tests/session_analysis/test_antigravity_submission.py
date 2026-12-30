"""Antigravity restricted records retain measured setup without leaking source data."""
from copy import deepcopy
import unittest
from fbn.session_analysis.submission import build_submission, validate_submission, SubmissionError
from tests.session_analysis.test_submission import sample, MARKER


class AntigravitySubmissionTests(unittest.TestCase):
    def test_cache_only_input_is_a_lower_bound_across_calls(self):
        from fbn.session_analysis.transports.gemini import _usage
        summary, analysis, _, _ = sample()
        profile = {"harness": "antigravity", "transport": "antigravity-cli",
                   "model": "gemini-4-hydrogen", "reasoning_effort": "medium"}
        raw = dict(cache_read_tokens=20, output_tokens=5, thinking_tokens=3, total_tokens=15)
        calls = [{"usage": _usage(raw)}, {"usage": _usage(dict(raw, input_tokens=10))}]
        usage = build_submission(summary, analysis, profile, calls)["provenance"]["evaluation_usage"]
        self.assertEqual(usage["input_tokens"], 50)
        self.assertEqual(usage["cached_input_tokens"], 40)
        self.assertTrue(usage["partial"])

    def test_overall_and_segment_setups_preserve_distinct_harness_and_mixed_models(self):
        summary, analysis, profile, calls = sample()
        summary['configuration']['harness'] = {'name': 'antigravity', 'provider': 'google', 'runtime': '2.39.0'}
        segments = summary['configuration']['segments']
        segments[0]['configuration'] = {'model': 'gemini-3-pro', 'provider': 'google', 'effort': 'high'}
        segments.append(deepcopy(segments[0]))
        segments[1]['configuration'] = {'model': 'claude-sonnet-4.6', 'provider': 'anthropic', 'effort': 'unknown'}
        record = build_submission(summary, analysis, profile, calls)
        validate_submission(record)
        self.assertEqual([item['model'] for item in record['work_setup']], ['gemini-3-pro', 'claude-sonnet-4.6'])
        for item in record['work_setup'] + [segment['setup'] for segment in record['setup_segments']]:
            self.assertEqual(item['harness'], 'antigravity')
            self.assertEqual(item['runtime_version'], '2.39.0')
        self.assertNotIn(MARKER, str(record))
        record['work_setup'][0]['harness'] = 'gemini-cli'
        validate_submission(record)
        record['setup_segments'][0]['setup']['harness'] = 'invented-harness'
        with self.assertRaises(SubmissionError):
            validate_submission(record)


    def test_gemini_evaluator_provenance_is_preserved_independently_of_work(self):
        summary, analysis, _, calls = sample()
        summary['configuration']['harness'] = {'name': 'antigravity'}
        profile = {'harness': 'antigravity', 'transport': 'antigravity-cli',
                   'model': 'gemini-4-hydrogen', 'reasoning_effort': 'medium'}
        calls = [dict(call, reported_model=profile['model']) for call in calls]
        record = build_submission(summary, analysis, profile, calls)
        self.assertEqual(record['provenance']['evaluator'], dict(
            profile, model_identity='reported_match', reasoning_effort_source='requested'))
        self.assertEqual(record['work_setup'][0]['harness'], 'antigravity')
        validate_submission(record)
        for field, value in [('model', 'gemini-future-private-model'),
                             ('transport', 'private-model-endpoint'),
                             ('harness', 'unrecognized-provider'),
                             ('reasoning_effort_source', 'inferred')]:
            invalid = deepcopy(record)
            invalid['provenance']['evaluator'][field] = value
            with self.subTest(field=field), self.assertRaises(SubmissionError):
                validate_submission(invalid)

    def test_gemini_model_mismatch_cannot_be_published_as_requested_model(self):
        summary, analysis, _, _ = sample()
        profile = {'harness': 'antigravity', 'transport': 'antigravity-cli',
                   'model': 'gemini-4-hydrogen', 'reasoning_effort': 'medium'}
        with self.assertRaisesRegex(SubmissionError, 'model_identity_mismatch'):
            build_submission(summary, analysis, profile, [{'reported_model': 'gemini-3-pro'}])
