from contextlib import nullcontext
from io import BytesIO
import json
import time
import unittest
from unittest.mock import patch

from fbn.session_analysis import opencode_forms
from fbn.session_analysis.input import InputError
from fbn.session_analysis.workflow import FeedbackPending, QUESTIONS


SESSION_ID = "ses_feedback_fixture"
FORM_ID = "frm_feedback_fixture"
PATH = f"/api/session/{SESSION_ID}/form"


def form_state(status, **extra):
    return {"sessionID": SESSION_ID, "id": FORM_ID, "state": {"status": status, **extra}}


def event(kind, form_id, session_id=SESSION_ID):
    return b"data: " + json.dumps({"type": kind, "data": {"id": form_id, "sessionID": session_id}}).encode() + b"\n\n"


class OpenCodeFormsTests(unittest.TestCase):
    def test_asks_one_native_form_and_waits_for_its_own_answer(self):
        events = BytesIO(event("form.replied", FORM_ID, "ses_unrelated_fixture") +
                         event("form.replied", "frm_unrelated_fixture") +
                         event("form.replied", FORM_ID))
        with patch.object(opencode_forms, "_SessionForms") as factory:
            client = factory.return_value
            client.response.return_value = nullcontext(events)
            client.request.side_effect = [
                form_state("pending"), form_state("pending"),
                form_state("answered", answer={"will_use": "Yes", "worked_score": "4"}),
            ]
            answers = opencode_forms.ask_feedback(SESSION_ID, QUESTIONS, time.monotonic() + 30)

        self.assertEqual(answers, {"will_use": True, "happy_with_work": None, "worked_score": 4})
        method, path, payload = client.request.call_args_list[0].args
        self.assertEqual((method, path), ("POST", PATH))
        self.assertEqual([field["key"] for field in payload["fields"]],
                         ["will_use", "happy_with_work", "worked_score"])
        self.assertTrue(all("Skip" in [option["value"] for option in field["options"]] for field in payload["fields"]))
        self.assertEqual([call.args for call in client.request.call_args_list[1:]],
                         [("GET", f"{PATH}/{FORM_ID}"), ("GET", f"{PATH}/{FORM_ID}")])

    def test_dismissal_and_stream_loss_defer(self):
        cases = [
            (BytesIO(event("form.cancelled", FORM_ID)), [form_state("cancelled")], "GET"),
            (BytesIO(), [None], "DELETE"),
        ]
        for stream, final_response, final_method in cases:
            with self.subTest(final_method=final_method), patch.object(opencode_forms, "_SessionForms") as factory:
                client = factory.return_value
                client.response.return_value = nullcontext(stream)
                client.request.side_effect = [form_state("pending"), form_state("pending"), *final_response]
                with self.assertRaises(FeedbackPending):
                    opencode_forms.ask_feedback(SESSION_ID, QUESTIONS, time.monotonic() + 30)
                self.assertEqual(client.request.call_args.args, (final_method, f"{PATH}/{FORM_ID}"))

    def test_mismatched_form_owner_cannot_supply_feedback(self):
        with patch.object(opencode_forms, "_SessionForms") as factory:
            client = factory.return_value
            client.response.return_value = nullcontext(BytesIO())
            client.request.return_value = {**form_state("pending"), "sessionID": "ses_unrelated_fixture"}
            with self.assertRaisesRegex(InputError, "opencode_feedback_unavailable"):
                opencode_forms.ask_feedback(SESSION_ID, QUESTIONS, time.monotonic() + 30)
        client.request.assert_called_once()

    def test_skips_and_invalid_choices_are_distinct(self):
        self.assertIsNone(opencode_forms._answers(dict.fromkeys(opencode_forms.FEEDBACK_CHOICES, "Skip")))
        with self.assertRaisesRegex(ValueError, "Invalid OpenCode feedback choice"):
            opencode_forms._answers({"worked_score": "9"})


if __name__ == "__main__":
    unittest.main()
