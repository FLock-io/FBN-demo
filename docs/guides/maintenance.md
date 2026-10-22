# Maintenance and releases

## Glossary

- FBN: FLock Benchmark Network. Skill: reusable instructions and supporting tools.
- Generated runtime: a copy of maintained code built for standalone use. ZIP: the release archive format.
- CI: continuous integration, automated checks for changes. Vercel: the fictional-demo hosting platform.
- JSON: structured text records. Checkpoint: private state used to resume processing safely.

## Maintained paths

Edit `fbn/` for Python behavior and `web/` for browser screens. Never hand-edit `skills/fbn-task-summary/scripts/fbn/` or its `fbn_capture/` compatibility aliases. Skill instructions and examples are maintained under `skills/fbn-task-summary/`. Tests are grouped under `tests/`.

Run all commands from the repository root, or invoke the scripts by absolute path:

```bash
python3 scripts/build_skill.py
python3 scripts/check.py
```

The builder synchronizes runtime/manifest and creates `dist/fbn-task-summary.zip`. Its `--check` mode verifies the saved archive's complete member list and contents as well as generated code. Identical inputs produce identical archive bytes. The complete check command needs Node.js for browser-loader and syntax checks, plus permission to bind temporary loopback ports for local web tests. Application and summary runtime still require only Python 3.9+.

The GitHub workflow runs the same checks on Python 3.9 and 3.12. It does not deploy. Before committing, stage only the intended files and run `python3 scripts/check_repository_privacy.py` so new staged files are included in the tracked-file scan. That scan also reads archive members, but does not remove disclosures from historical commits or establish that arbitrary untracked files are safe.

## Compatibility

`python3 -m collector`, its earlier summary module commands and `FBN-summary-skill/scripts/` remain thin forwarding wrappers. Examples, full instructions and maintained source moved. New work should use `python3 -m fbn`, `python3 -m fbn.summaries.batch`, and `skills/fbn-task-summary/scripts/`. No private source logs or databases are migrated by these wrappers.

## Fictional hosted release

The recorded project address is [fbn-demo.vercel.app](https://fbn-demo.vercel.app). Inspect the current linked project before an authorized deployment:

```bash
python3 scripts/build_hosted.py
python3 -m unittest tests.hosted.test_hosted -v
vercel project inspect --non-interactive
vercel deploy --prod --yes
```

Link the authorized team/project first if the clone is unlinked. `public/` is generated and ignored; local pages never load the hosted adapter. `api/demo.py` supports fictional state only, reconstructing it in a fresh temporary database per request. The shared URL map preserves all existing browser routes. `.vercelignore` and function packaging exclude private records, skill packages, release archives and local verification output. A commit does not confirm a new deployment.

## Documentation

Update [the architecture](../architecture.md) for changed dependencies and contracts, and keep [the checkpoint](../../GOAL_STATE.md) short. Dated evidence belongs in `docs/history/`; clarify its observation date. Every materially edited behavior-guiding document needs a near-top glossary. Keep private task/account content under ignored `data/local/` or `output/local/`.
