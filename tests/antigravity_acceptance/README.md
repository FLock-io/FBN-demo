# Antigravity acceptance tests

## Glossary

- FBN means FLock Benchmark Network. Antigravity is the app hosting the chat. Its skill is the installed set of instructions and commands for reviewing a session.
- The evaluator extracts evidence from a conversation and assesses the result. Here it returns scripted responses to fictional conversations.
- A restricted submission is the saved report. It contains allowed measurements, labels and ratings. A private archive would also contain the detailed conversation.
- A mock service receives test uploads on this computer at `127.0.0.1`. The tests use fictional credentials and disposable folders.
- A fingerprint identifies the complete reviewed report, including its record identifier, revision and answers. A change to any of those values invalidates a pending upload choice.
- Node.js runs the browser report checks from the command line. The fake `agy` program stands in for Antigravity’s model client.

## Run the suite

From this checkout with Python 3.9 or later and Node.js 22.23 or later on macOS or Linux, run

```sh
python3 -m tests.antigravity_acceptance
```

Append `-v` for individual Python test names. The suite needs permission to open temporary local ports. It reports acceptance, component and browser checks separately. Missing Antigravity browser checks, skipped tests and failures stop acceptance. The focused runner restricts Python connections to this machine. Child processes receive a clean environment. The installed Python commands can connect only to their assigned mock and the browser reviewer runs with network connections disabled. These checks exercise the application’s networking paths without changing operating system permissions. The repository-wide `python3 scripts/check.py` also discovers the new tests.

## What a pass establishes

| Step | Expected behavior | Tests |
| --- | --- | --- |
| Install the skill | The assisted and dedicated installers produce identical instructions. Project, user and extracted bundle installs use the intended launchers. Reinstalling preserves existing files. The assisted install runs both assessment stages and applies upload choices from a separate workspace. | [Assisted installer](../integration/test_install_session_skill.py), [dedicated installer](../session_analysis/test_antigravity_install.py), [installed commands](test_installed.py) |
| Inspect and ask | Inspection returns the three single-choice questions below. No evaluation, save or request occurs before feedback. The helper rejects incomplete forms, changed chats, duplicate runs and expired feedback. | [Capture](../session_analysis/test_antigravity_capture.py), [chat adapter](../session_analysis/test_antigravity_live.py), [questions](test_session_upload.py) |
| Assess the session | Both stages run in order. The fictional three-turn chat yields six inspected messages, four validated evidence items and zero rejected items. Expected automatic labels remain separate from the reviewer’s answers. | [In-chat workflow](test_session_upload.py), [evaluator protocol](../session_analysis/test_gemini_transport.py) |
| Save and validate | The returned report equals the single owner-only file in the dated folder. The file passes validation and excludes the chat text, chat identifier, private narrative and key. Preview saves nothing. | [Local report](test_session_upload.py), [batch](../session_analysis/test_antigravity_batch.py), [Antigravity fields](../session_analysis/test_antigravity_submission.py), [shared validation](../session_analysis/test_submission.py) |
| Decide and send to the mock | On first use choose “Ask me each time”, then “Upload”. The mock receives exactly one file matching the saved report. Each new save needs a new choice in ask mode. Preview, decline, dismissal and a changed or invalid file send nothing. Tests also cover automatic uploads, never uploading, a missing key and failed requests. | [In-chat decisions](test_session_upload.py), [shared upload behavior](../session_analysis/test_upload.py) |
| Change a report while a choice is pending | A newer revision, different report or edited answer with an unchanged revision returns `submission_changed`. A stale answer cannot change preferences or record a successful upload. | [Installed decision](test_installed.py), [shared decisions](../session_analysis/test_upload.py) |
| Change settings while a question is open | Switching to Never invalidates both old setup and share choices. The setting, saved report and history stay unchanged. | [Installed choices](test_installed.py), [decision checks](../session_analysis/test_upload.py) |
| Recover an unconfirmed upload | A missing receipt leaves the upload unconfirmed. An explicitly approved retry requires the original fingerprint. Edits at the same revision, a newer revision or switching to Never prevent a second request. An unchanged retry confirms the duplicate and records that revision without another evaluation. | [Installed retry](test_installed.py), [receipt and history checks](../session_analysis/test_upload.py) |
| Reopen a report | The browser reviewer validates the actual saved file. Separate tests check model details and invalid fields without opening a browser. | [Saved file](test_session_upload.py), [restricted reviewer](../task_summary/restricted_review.test.cjs) |
| Check test isolation | The runner rejects skipped or empty browser runs. Children drop credentials and proxy settings. | [Runner checks](test_runner.py) |

## Feedback form

| Question | Choices in order |
| --- | --- |
| Will I use this result? | Yes, No, Skip |
| Was I happy with the work? | Positive, Neutral, Negative, Skip |
| Did the result actually work? | 1, 2, 3, 4, 5, Skip |

A score of 1 means it did not work and 5 means it fully worked. Choosing the Skip option leaves a rating unanswered. Cancelling the questionnaire prevents publication.

## What still needs a person

The tests simulate the app’s chat records and form responses. For a separate desktop acceptance pass, check that the slash menu discovers the skill, a single questionnaire displays all three pages, and switching between two fictional conversations keeps the correct chat selected. Live evaluator access and the usefulness of its judgments also need a separate check. Even a live preview sends eligible dialogue to the evaluator. Keep real submission uploads disabled.
