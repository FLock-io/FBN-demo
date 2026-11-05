"""Sanitized regressions for host context, real requests and extraction provenance."""
import hashlib
import json
from pathlib import Path
import unittest

from fbn.session_analysis.capture.conversation import ConversationCapture, describe
from fbn.session_analysis.capture.instructions import extract_user_content


class InstructionTests(unittest.TestCase):
    def test_eighteen_known_injected_record_structures(self):
        cases = json.loads((Path(__file__).parent/'fixtures/injected_records.json').read_text())
        self.assertEqual(len(cases), 18)
        for case in cases:
            with self.subTest(case=case['case']):
                extracted = extract_user_content(case['text'])
                self.assertEqual(extracted['text'], '')
                self.assertEqual(extracted['classification'], 'injected_context')
                self.assertEqual(extracted['source_text_sha256'], hashlib.sha256(case['text'].encode()).hexdigest())

    def test_real_plugin_and_skill_requests_are_not_keywords_to_exclude(self):
        for text in ('Please list the plugins I can use.', 'Explain how this skill works.',
                     'Build a skill that recommends plugins.', 'Fix the skills configuration.',
                     'Explain the <skill> element and its fields.',
                     'Please explain this example:\n```xml\n<recommended_plugins>example</recommended_plugins>\n## My request:\n```',
                     '> <skill>quoted example</skill>\nExplain the quote.'):
            with self.subTest(text=text):
                self.assertEqual(extract_user_content(text)['text'], text)

    def test_every_known_context_shape_preserves_surrounding_requests(self):
        cases = json.loads((Path(__file__).parent/'fixtures/injected_records.json').read_text())
        for case in cases:
            with self.subTest(case=case['case']):
                text = 'Please compare the plugins.\n' + case['text'] + '\nThen write a skill.'
                result = extract_user_content(text)
                self.assertEqual(result['classification'], 'mixed')
                self.assertEqual([line for line in result['text'].splitlines() if line],
                                 ['Please compare the plugins.', 'Then write a skill.'])
                spans = result['segments']
                self.assertEqual(spans[0]['start'], 0)
                self.assertEqual(spans[-1]['end'], len(text))
                self.assertTrue(all(a['end'] == b['start'] for a, b in zip(spans, spans[1:])))

    def test_request_after_environment_and_agents_is_preserved(self):
        for text in ('<environment_context>Fake host</environment_context>\nPlease inspect the chart.',
                     '# AGENTS.md instructions for /fictional\n<INSTRUCTIONS>Fake instructions</INSTRUCTIONS>\nPlease inspect the chart.',
                     '<INSTRUCTIONS>Fake instructions</INSTRUCTIONS>\n## My request:\nPlease inspect the chart.'):
            self.assertEqual(extract_user_content(text)['text'], 'Please inspect the chart.')

    def test_metadata_excludes_context_without_structural_text_markers(self):
        result = extract_user_content('Fictional host policy', {
            'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['agents_md.instructions']}})
        self.assertEqual(result['text'], '')
        self.assertEqual(result['classification'], 'injected_context')
        self.assertEqual(result['segments'][0]['rule'], 'source_context_record')

    def test_metadata_aligns_context_and_user_parts(self):
        data = {'content': [{'text': 'Fake host policy'}, {'text': 'Please improve the skill.'}],
                'internal_chat_message_metadata_passthrough': {
                    'content_item_kinds': ['agents_md.instructions', 'user.text']}}
        result = extract_user_content('Fake host policy\nPlease improve the skill.', data)
        self.assertEqual(result['text'], 'Please improve the skill.')
        self.assertEqual(result['classification'], 'mixed')

    def test_future_metadata_part_does_not_replace_later_known_request(self):
        data = {'content': [{'text': 'Unknown host block'}, {'text': 'Please keep this request.'}],
                'internal_chat_message_metadata_passthrough': {
                    'content_item_kinds': ['future.host_kind', 'user.text']}}
        result = extract_user_content('Unknown host block\nPlease keep this request.', data)
        self.assertEqual(result['text'], 'Please keep this request.')
        self.assertEqual(result['classification'], 'mixed')
        self.assertTrue(any(s['kind'] == 'unknown' for s in result['segments']))

    def test_unclear_source_or_unclosed_envelope_is_unknown(self):
        for text, data in (
            ('<skill>Missing closing marker', {}),
            ('<codex_internal_context source="other">Unclear</codex_internal_context>', {}),
            ('Unclear source', {'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['future.host_kind']}}),
            ('Unclear boundary', {'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['agents_md.instructions', 'user.text']}}),
            ('<send_user_message_question_reply>not JSON</send_user_message_question_reply>', {})):
            with self.subTest(text=text):
                result = extract_user_content(text, data)
                self.assertEqual(result['classification'], 'unknown')
                self.assertEqual(result['text'], '')
        self.assertEqual(extract_user_content('<skill>Unclosed\n## My request:\nPlease keep this.')['text'], 'Please keep this.')

    def test_goal_objective_preserves_surrounding_requests(self):
        result = extract_user_content('First request.\n<codex_internal_context source="goal"><objective>Second request.</objective>Fake host content</codex_internal_context>\nThird request.')
        self.assertEqual(result['origin'], 'user_provided_goal')
        self.assertEqual(result['text'], 'First request.\nSecond request.\nThird request.')

    def test_initial_request_and_later_requests_have_traceable_decisions(self):
        capture = ConversationCapture()
        rows = ['<recommended_plugins>Fake list</recommended_plugins>',
                '<environment_context>Fake context</environment_context>\nBuild the plugin.',
                'Please add skill support.']
        for index, text in enumerate(rows):
            capture.message({'role': 'user', 'content': text}, 'work', None, index * 100, 'raw_message')
        conversation = capture.finish().project(['work'])
        self.assertEqual(describe(conversation)['objective'], 'Build the plugin.')
        self.assertEqual(describe(conversation)['requirements'], ['Please add skill support.'])
        self.assertEqual(conversation['coverage']['user_instructions'], 2)
        self.assertEqual(len(conversation['extraction_records']), 3)
        self.assertEqual(conversation['extraction_records'][0]['source_records'][0]['byte_offset'], 0)
        self.assertNotIn('Fake list', json.dumps(conversation))
        self.assertEqual(rows[0], '<recommended_plugins>Fake list</recommended_plugins>')

    def test_no_substantive_request_means_unknown_objective(self):
        capture = ConversationCapture()
        capture.message({'role': 'user', 'text': '<skill>Unclear'}, 'work', None, 0, 'raw_message')
        result = capture.finish().project(['work'])
        self.assertIsNone(describe(result)['objective'])
        self.assertEqual(result['coverage']['uncertain_user_records'], 1)


if __name__ == '__main__':
    unittest.main()
