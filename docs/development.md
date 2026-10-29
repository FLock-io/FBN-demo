# Development, builds and verification

## Glossary

- FBN: FLock Benchmark Network. Fixture: fictional input used for examples and tests.
- Integration check: a check spanning component boundaries. Loopback: the local-only network address `127.0.0.1`.
- API: the interface used by browser pages to request data and actions. ZIP: the portable archive format.
- Portable bundle: generated instructions and executable dependencies that run outside this checkout.
- CI: continuous integration, automated repository checks. Vercel: the fictional demonstration's hosting platform.

## Maintain source once

Edit the three components under `fbn/` and their matching folders under `web/`. `fbn/app/assets.py` owns public asset routes for both local and hosted serving. Tests follow the same ownership under `tests/`; shared server/hosting/privacy checks live in `tests/integration/`.

The root README explains the system. `usage.md` owns operations and `architecture.md` owns dependencies and data boundaries. Dated observations belong in `history/`; avoid duplicating current instructions across multiple checkpoints. Behaviour-guiding documents require a near-top glossary.

## Checks

Python 3.9+ runs the application and tests; Node.js runs browser-code and syntax checks. The complete command is:

```bash
python3 scripts/check.py
```

It runs all Python tests recursively, all browser-code tests, a temporary portable build, maintained-source privacy checks and JavaScript syntax checks. Local HTTP tests need permission to bind temporary loopback ports. They use temporary data directories and fictional sources. No model execution, upload or deployment is part of this command.

Focused commands:

```bash
python3 -m unittest discover -s tests -v
node --test tests/task_summary/*.test.cjs tests/task_analytics/*.test.cjs tests/dashboard/*.test.cjs tests/integration/*.test.cjs
python3 scripts/build_skill.py --check
python3 scripts/check_repository_privacy.py
git diff --check
```

The privacy scanner reads tracked files plus new maintained files under the known source, test and documentation paths. It also inspects a generated portable archive when present. Unrelated untracked research files are outside that source allowlist; a clean scan is not evidence that arbitrary private files are publishable. Inspect any additional publication files explicitly. Historical commits are outside the scan.

## Portable summary build

```bash
python3 scripts/build_skill.py
```

Output: ignored `output/build/fbn-task-summary.zip`. Use `--zip PATH` for another destination. The builder reads maintained instructions/examples from `fbn/task_summary/skill/` and selected Python modules from `fbn/`, assembling their executable copies and checksum manifest inside the archive. It never synchronises a second tracked source tree.

`--check` builds and verifies a temporary archive without requiring a committed or pre-existing bundle. Distribution tests also extract a real generated archive, run task and batch flows outside the repository, simulate unavailable Unix file locking, reject changed/extra/duplicate archive members, and check reproducible bytes.

Older Python import/command aliases have been removed. Current commands are `python3 -m fbn task-summary`, `batch-summary` and `analytics`. Earlier browser addresses remain centrally mapped or redirected with their query context preserved.

## Fictional hosted build

```bash
python3 scripts/build_hosted.py
python3 -m unittest tests.integration.test_hosted -v
```

The builder recreates ignored `public/` from the shared asset map and injects `web/shared/hosted.js`. It publishes browser assets only. `api/demo.py` reconstructs one visitor's fictional captured-task state in a temporary database. It never reads personal sources or starts analytics. Browser-selected summaries stay in page memory; reviews are downloaded rather than saved by the hosted service.

`vercel.json` and `.vercelignore` exclude local data, environment files, output, tests, user documents and summary-skill instructions. Changes to those rules need review alongside the build. Git ignore rules alone do not control deployment uploads.

The recorded project is `https://fbn-demo.vercel.app`. Inspect the live linked project before any separately authorised deployment. Repository CI checks Python 3.9 and 3.12; it does not deploy. A successful local check or committed source does not establish that CI ran or the website was updated.

## Source-only restructure verification

The previous complete source is Git commit `03a3214`. Existing private paths and record formats remain unchanged. Verify review persistence, selection/revision matching, analytics freshness and saved-result loading, dashboard separation of captured tasks and session analysis, and the fictional hosted build after shared-path changes. Test fixtures must not modify the active personal library or source logs.
