# Summary upload plan — 2026-12-07

## Glossary

- FBN: FLock Benchmark Network. Skill: reusable agent instructions and helpers. Harness: the agent environment running a conversation (Codex, OpenCode, DSH, pi, Claude).
- Submission: the restricted `fbn-session-submission-1` JSON record. Revision: the integer that increases when feedback is added to the same `record_id`.
- Upload service: the `fbn-ui` application (`Flock/fbn/fbn-ui`, Next.js, Supabase storage, Postgres through Prisma, Upstash rate limits).
- API key: a `flk_` credential created on the upload service's website. Owner: the person (Google account email) a key belongs to.
- Mode: the user's upload preference — `ask`, `auto` or `never`. Sidecar: a small file stored beside a saved submission.
- Idempotent: repeating a request leaves the same final state. Receipt: the service's response describing a stored record.
- JSON path: the location of a field inside a JSON document, such as `/analytics/outcomes/acceptance/label`.

## Purpose and scope

Let a user send the restricted submission produced by the session-analysis skill to the upload service, either automatically or after a per-session question. Two repositories change:

- **FBN-demo** (this repository): the client — settings, credentials, uploader, prompts, commands.
- **fbn-ui**: the service — a validated submissions endpoint with deduplication.

The two sides share one contract (section 1). After the contract is frozen they can be built in parallel by separate agents with disjoint ownership. Nothing here is implemented, committed or deployed.

## Accepted behaviour (settled)

- Three modes: **ask** (question after each saved summary), **auto** (upload every saved summary), **never** (local only). The skill works with no key and no setup.
- The API key is never typed into a chat. It comes from a terminal command or the `FBN_API_KEY` environment variable, and is stored outside the skill folder with owner-only permissions.
- Fail closed: a dismissed or unanswered question means no upload. The model cannot enable upload, choose the endpoint or supply a key through any tool argument.
- Only a record that passes `validate_submission` is sent, over HTTPS (plain HTTP only for loopback tests). The private archive is never uploaded.
- `--no-save-submission` means no upload. Batch mode never prompts and uploads only with an explicit `--upload`.
- A failed upload never fails or hides the local save. The result says "uploaded" only after a success response from the service.

## Decisions still needed

| # | Decision | Recommended default |
|---|---|---|
| 1 | Production base URL, and whether it is pinned in the skill | Decided 2026-12-08: pinned to `https://fbn-interface.vercel.app`; override only through `setup --base-url` or `FBN_BASE_URL` |
| 2 | Deduplicate per key or per owner | Per owner email, so a rotated key can still update an earlier record |
| 3 | New endpoint or stricter existing endpoint | New `POST /api/v1/submissions`; leave `/api/v1/uploads` unchanged |
| 4 | Deletion path | Document a request process in the consent text now; add an owner-only delete later if wanted |
| 5 | Size limit for submissions | Start at 256 KiB, then tighten after measuring real records (none were available locally) |
| 6 | Claude chat and Cowork in version 1 | Out of scope (no terminal for key entry, restricted network). Claude Code in scope |

## 1. Shared contract (version 1)

### Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/submissions` | Store one validated submission. Multipart form, field `file`, header `Authorization: Bearer flk_…` |
| `GET /api/v1/whoami` | Check a key without uploading. Returns `200 {"prefix":"flk_xxxxxxxx"}` for a working key and `401` otherwise. The upload API has no such check today, so setup could not verify a key without storing a junk file. The response never includes the email |

### Upload request

- The client sends the filename `<record_id>.json`, never the local file name. Local names can carry a session label derived from a source filename.
- Required: the submission is one JSON object with `schema` equal to `fbn-session-submission-1`.

### Responses

| Status | Body `status` or `code` | When |
|---|---|---|
| 201 | `created` | A new `(owner, record_id, revision)` was stored |
| 200 | `duplicate` | The same owner, record and revision with identical content was already stored. The original receipt is returned |
| 409 | `revision_conflict` | The same revision was already stored with different content |
| 409 | `stale_revision` | A higher revision is already stored |
| 422 | see below | The file is not a valid submission |
| 401, 413, 415, 429, 5xx | as in `docs/upload-api.md` | Unchanged. `429` carries `Retry-After` |

Success body: `{ "id", "recordId", "revision", "status", "sizeBytes", "createdAt" }`.

Rejection body for `422`: `{ "error": "<message>", "code": "<code>", "issues": [ { "path": "/json/path", "code": "<issue code>" } ] }`.

- Top-level `code` is one of `invalid_json`, `not_a_submission`, `unsupported_schema_version`, `invalid_structure`, `invalid_consistency`.
- Issue `code` is one of `type`, `enum`, `range`, `format`, `pattern`, `length`, `missing`, `unknown_field`, `count`, `consistency`.
- At most 20 issues. Responses never repeat submitted values. For an unknown field, `path` is the parent object, never the unknown key.

### Versioning

- The server schema is generated from `SUBMISSION_SCHEMA` in `fbn/session_analysis/submission.py`. That schema pins `skill_version`, `pipeline_version`, the evaluator model list and the harness list, so any client change to them needs the server updated first.
- Release order: update and deploy the server schema, then release the skill.
- A breaking change creates a new contract name (`fbn-session-submission-2`). The server can accept both.
- Unknown contract or version values return `unsupported_schema_version`, so the skill can say "update the skill" instead of "invalid file".

## 2. Server work (fbn-ui)

Owner: the fbn-ui agent. Read `AGENTS.md` and `node_modules/next/dist/docs/` first, because this Next.js version differs from older ones.

### 2.1 Database

The Prisma schema is pulled from the database (`pnpm db:pull`) and the repository has no migrations folder. So the change is a SQL migration applied in Supabase first, followed by `pnpm db:pull`.

Add to `ApiUpload`: `recordId` (text, nullable), `revision` (integer, nullable), `contentSha256` (text, nullable), `ownerEmail` (text, nullable, copied from the key's email at insert time). Existing rows keep nulls. Add a unique index on `(ownerEmail, recordId, revision)` and an index on `(ownerEmail, recordId)`.

The table is append-only: every accepted revision is a new row and a new storage object.

### 2.2 Validator module

Create `src/server/submission/` with:

- `schema.json` — generated, not hand-written. A small script in FBN-demo prints `json.dumps(SUBMISSION_SCHEMA)`. A test in this repository already compares the JavaScript copy to that schema, so the export path is proven.
- `validate.ts` — a TypeScript port of the checker in [web/task-summary/review.js](../../web/task-summary/review.js), which already implements the structural walk and all cross-field checks. Change it to collect issues with paths instead of throwing at the first error.
- Cross-field checks, matching `validate_submission`:
  - feedback `source` is present exactly when an answer is present;
  - `quality.input_truncated` is false;
  - segment numbers run 1 to n;
  - tool total equals the sum of counts when `counts_complete` is true;
  - each usage block's `missing` flag equals "all token fields null";
  - cached tokens do not exceed input tokens, and reasoning tokens do not exceed output tokens.
- Array length caps well below the client's 100,000.
- A cheap backstop: reject any file whose raw text contains a string shaped like an API key (`flk_` plus 43 URL-safe characters).

Use no new dependency unless a reviewer prefers a schema library. Reusing the proven review.js logic keeps both sides identical.

### 2.3 Endpoint flow

Same order as the existing upload endpoint, with the submission size limit and validation added. Fail at the first failing step:

1. Method must be `POST`.
2. IP rate limit.
3. API key.
4. Key rate limit.
5. Declared `Content-Length` against the limit.
6. Multipart body (`readMultipartFile` already takes a `maxBytes` option).
7. UTF-8 and JSON parse.
8. Schema and cross-field validation.
9. Duplicate lookup by `(ownerEmail, recordId, revision)` and by highest stored revision. Return `200 duplicate`, `409`, or continue.
10. Store the **canonical** form: the validated value re-serialised as compact JSON. This removes whitespace, byte-order marks and duplicate-key ambiguity, so the stored data is exactly what was validated. The content hash is of this canonical text. This endpoint therefore does not store byte for byte, unlike `/uploads`; document that.
11. Insert the row. If the unique index rejects a concurrent duplicate, delete the just-stored object and answer from the existing row.

`GET /api/v1/whoami` reuses the existing key check and the IP and key rate limits.

### 2.4 Tests

- Valid records, generated by FBN-demo's `build_submission`, committed as fixtures.
- Invalid fixtures, one per rule: extra top-level field, nested extra field, narrative-like string in a label, wrong enum, negative count, malformed `record_id`, bad date, truncated input flag, wrong segment order, inconsistent tool total, inconsistent usage, over-size file, wrong contract, unsupported version, array over the cap, an embedded `flk_` key.
- Duplicate, conflict, stale revision, higher revision accepted, concurrent duplicate, key rotation updating an earlier record.
- Responses never contain submitted values.
- A drift test: `schema.json` equals the FBN-demo export, using a recorded hash.

### 2.5 Documentation

Update `docs/upload-api.md` and `README.md` with the new endpoint, responses and the stored-canonical-form note. Make the "no idempotency" paragraph describe the submissions endpoint accurately.

## 3. Client work (FBN-demo)

Owner: the FBN-demo agent. Follow `AGENTS.md`: keep parsing and analysis free of network code, keep output behaviour for existing commands unchanged, and add a `## Glossary` to every behaviour-guiding file you materially edit.

### 3.1 Modules

- `fbn/session_analysis/upload_config.py` — settings and credentials.
- `fbn/session_analysis/upload.py` — multipart building, sending, retries, result codes. Standard library only (`urllib`), since the skill has no third-party dependencies.

The upload call belongs in the application layer after publication succeeds. Do not call it from `capture/`, `analysis/` or `transports/`. Read `invocation.py`, `cli.py` and `workflow.py` to choose the exact seam.

### 3.2 Settings and credentials

- Non-secret settings (`mode`, `base_url`) live in a JSON file in the user's config directory (for example `~/.config/fbn/upload.json`), outside the checkout and any bundle.
- Key lookup order: `FBN_API_KEY`, then an owner-only credentials file beside the settings, written atomically with mode `0600` (reuse the staging approach in `output_policy.py`). No keychain in version 1.
- Check the key format locally (`flk_` plus 43 URL-safe characters), then verify it with `GET /api/v1/whoami`.
- A missing settings file means "unset". Interactive in-session runs then ask for the mode. Batch and non-interactive runs behave as `never`.
- The key never appears in output, exceptions, logs, tool results, archives or tracked files. Exceptions and result codes are standardised. No raw diagnostics are written.

### 3.3 Uploader behaviour

- Validate with `validate_submission` before any network call. Refuse anything whose schema is not `fbn-session-submission-1`, which excludes the private archive.
- Timeout 60 seconds. On `429`, honour `Retry-After` up to 60 seconds, otherwise leave the record pending. On `5xx` and network errors, retry at 2, 4 and 8 seconds. Because the server now deduplicates, retrying an uncertain timeout is safe.
- Do not retry `400`, `401`, `405`, `413`, `415`, `422` or `409`. Treat `401` as "run setup again".
- Result codes: `uploaded`, `duplicate`, `not_configured`, `key_missing`, `unauthorized`, `rate_limited`, `unreachable` (including a blocked sandbox), `rejected` (with the issue paths), `stale_revision`, `server_error`.
- Record `record_id`, `revision`, status and receipt `id` in a central upload ledger (`uploads.json`) in the user configuration folder, keeping the highest confirmed revision separate from the latest attempt. It holds no key and no URL secret. (Implemented as a central ledger rather than a sidecar beside each summary, because Task Analytics and the dashboard scan summary folders.)

### 3.4 Modes in the flow

| Mode | After the submission is saved |
|---|---|
| `auto` | Upload without asking. The final message states the result and how to change the mode |
| `ask` | Show what will be sent (the fixed field list and the saved file path). Ask through the host's structured choice prompt: **Upload** or **Don't upload** |
| `never` | Nothing is sent. One line states that upload is off |
| unset (first interactive run) | Ask which mode to use through the choice prompt. Write the choice through the helper, not through the model. If a key is missing, say how to run the setup command in the user's own terminal. The run still saves locally |

- The new questions use the same visible-choice rules as the feedback questions in each harness. Dismissal or no answer means no upload and no stored setting.
- Per-harness work follows the existing feedback handoff pattern: Codex local skill (stdin handoff), OpenCode native form, DSH native command and compatibility skill, pi menus, Claude Code. Do Codex first, as the default route.
- Native tool schemas are unchanged: no `upload`, `mode`, `url` or `key` argument is added to any model-callable tool.
- When feedback is attached later and the revision rises: in `auto`, upload the new revision. In `ask`, print a hint with the retry command and do not prompt. The local web reviewer does not upload in version 1.
- Batch mode uploads only with `--upload`, one file at a time, stops on `401`, and reports files left pending when the hourly limit is reached.

### 3.5 Commands

Add to the public maintenance commands under `python3 -m fbn upload`:

- `setup` — terminal-only, hidden key entry, verifies the key.
- `status` — mode, host, key source (`env`, `file`, `missing`), never the key.
- `mode ask|auto|never`.
- `send FILE…` — upload saved submissions, including retries after a failure.
- `pending` — list saved submissions whose latest revision is not uploaded.

### 3.6 Packaging, checks and documents

- Both builders (`scripts/build_skill.py`, `claude/build_skill.py`) must include the new modules and no settings or credentials. Add the `flk_` shape to the credential patterns in `scripts/check_repository_privacy.py`.
- Update `README.md` (it currently states that no data is uploaded automatically), `docs/usage.md`, `docs/architecture.md` (ownership of the new modules, and replace the "network ingestion compatibility has not been established" sentence once the service contract is live), `docs/development.md` (it says `scripts/check.py` runs no uploads) and `AGENTS.md` (opt-in upload rules, key handling, hosted build never uploads).
- Update both `SKILL.md` files and `references/in-session.md` for the new questions.

### 3.7 Tests

All tests use a fake service on a temporary loopback port and fictional records:

- created, duplicate, `409`, `422`, `401`, `429` with `Retry-After`, `500` then success, timeout, connection refused;
- plain HTTP to a non-loopback host is refused;
- the multipart body carries a filename, and the filename is `<record_id>.json`;
- `--no-save-submission`, `never`, a dismissed question and batch without `--upload` all send nothing;
- `auto` sends once; `ask` sends only after an explicit Upload answer;
- a record that fails local validation, or a private archive, is never sent;
- a scan of captured output, logs and exceptions finds no key;
- the ledger entry is written and a later revision is detected as pending.

## 4. Order of work

1. Settle the decisions above and freeze section 1.
2. In parallel: the server (2.1–2.4) and the client core with its fake-server tests (3.1–3.3, 3.7).
3. Add the commands (3.5), then the Codex flow (3.4).
4. Add the remaining harnesses one at a time.
5. Update documents (2.5, 3.6).
6. Run the full `python3 scripts/check.py` and the fbn-ui `pnpm typecheck`, `pnpm lint` and `pnpm test`.
7. Test end to end against a preview deployment of the service, with a fictional record and a test key.
8. Release the server first, then the skill. Deployment and release need your explicit approval; a successful build is not a deployment.

## 5. Done when

- A fictional record uploads, repeats as `duplicate`, accepts a higher revision, and rejects every invalid fixture with a code and path but no echoed value.
- Every mode behaves as in 3.4 in each supported harness, verified in the actual harness and not only by mocks.
- No key appears anywhere except the credentials file and the request header.
- Documents state the new behaviour accurately, including that an upload is linked to the user's account.

## Limits

- This plan was written from a read of both repositories. The service tests and the FBN-demo checks were not run.
- Behaviour inside Codex, OpenCode, DSH, pi and Claude sandboxes (outbound network permission) is unverified and needs checking per harness.
- Real submission sizes are unknown, so the size limit is provisional.
- Claude chat and Cowork are excluded from version 1.
