# ReliefOps AI — development handoff

Updated: 2026-11-21

## Local implementation completed

- React + TypeScript operations console for authenticated report intake, processing, original image/audio review, duplicate decisions, inventory, dispatch approval, situation summaries, audio playback, shift handover and administrator account management.
- Backend API remains the authorization and safety authority. The UI does not call Nexus; bearer tokens are held in session-scoped browser storage.
- Alembic initial schema migration and migration configuration. Fresh-schema upgrade/downgrade and metadata parity are covered with isolated SQLite; offline SQL generation succeeds for the MySQL dialect.
- Additional API integration checks for multimodal upload persistence, viewer/coordinator/admin permissions, user provisioning/deactivation, token revocation, explicit dispatch approval and verified-only map coordinates.
- Dispatch format-repair retries preserve the prompt-injection, no-dispatch, P0 and human-approval constraints.
- Updated setup, prompt and AI usage documentation. The current checkout is Git-managed; `main` and `origin/main` are both at `512c3f3` (`Refresh glassmorphism operations console theme`).

## Local verification results

- Backend recheck on 2026-11-21: **115 tests passed**, with one Starlette/httpx deprecation warning. This run used Python 3.14.3 in an isolated `backend/.venv-local` environment with dependency versions permitted by `backend/requirements.txt`.
- MySQL: disposable `reliefops_test_concurrency` rehearsal passed. Alembic upgrade/downgrade and cleanup passed; 2 concurrent approvals produced exactly 1 successful claim, 1 stale-claim rejection and 1 open assignment. Sanitized metrics are in `eval/results/mysql_concurrency_latest.json`.
- Frontend recheck on 2026-11-21: `npm run build` passed (TypeScript and Vite production build). The generated `frontend/dist/` output is ignored by Git.
- Offline evaluation recheck on 2026-11-21: all coverage checks passed; 15 multimodal cases exist (5 text, 5 image, 5 audio), 10 prompt-injection cases span 6 categories, and 8 resource cases exist. The results timestamp was refreshed in `eval/results/local_evaluation_latest.json`.
- Deterministic duplicate-candidate evaluation: 4 definite cases, 2 true positives and 2 true negatives; precision/recall/F1 = 1.00 on this small fixture; one ambiguous case skipped.
- Deterministic priority agreement: 5/5. Source-backed people-count parser agreement: 5/5. Resource workflow scenarios: 8/8, with no open-assignment invariant violations.
- 40-report / 3-hour replay passed: 4 candidate comparisons, all 3 expected rooftop duplicate links confirmed by the synthetic coordinator oracle, and all life-threat reports retained P0.

Offline evaluation results use prepared fixtures and SQLite. The separate MySQL rehearsal establishes the no-double-assignment invariant for one concurrent two-approval race and a fresh-schema migration/rollback; it is not a production load benchmark. No result here establishes Nexus model quality or field performance.

## Remaining team/provider gates

1. **Nexus live verification:** prior calls against the configured account returned authentication errors; the team deferred further calls. Text normalization, image analysis, speech-to-text, dispatch drafting, summary generation and TTS therefore need a successful run with the assigned account and supported model IDs. The local tests use mocked Nexus responses or do not call Nexus.
2. **Captured evaluation media:** `evidence/` contains no evaluation files. The capstone plan calls for at least 3 captured/licensed images and 3 naturally recorded audio cases among the multimodal tests, with provenance and screenshots. Do not mark image/audio model cases as passed until those assets are collected and exercised.
3. **Adversarial model results:** the 10 injection definitions and local safety regressions are ready, but all 10 model-behavior outcomes remain `NOT_RUN`. Execute them against the enabled Nexus text, vision and audio models and record actual observations/screenshots.
4. **Token-efficiency evidence:** earlier individual calls recorded 314 prompt tokens for one duplicate assessment and 544 prompt tokens for one report normalization. There is no same-case baseline-versus-optimized comparison; do not claim token savings until both prompt versions are measured on the same cases and model.
5. **Existing MySQL installation:** the fresh disposable schema upgrade, concurrent-claim check and downgrade passed. Before baselining an existing database created by the old development `create_all` path, take a backup and compare table/column/index definitions. Only after a successful comparison should an operator run `alembic stamp head`; this changes migration metadata, not application rows.
6. **Production readiness:** HTTPS, rate limiting, browser security headers, secure session strategy, backup/restore, observability, load/concurrency tests, retention policy for uploaded media and independent security/domain review are deployment work, not verified by this capstone development run.

## Current environment and outstanding acceptance gates (2026-11-21)

- The checked-out `main` branch and `origin/main` match at `512c3f3`; the repository has no later remote commits. The newer Nexus evaluation changes described in the linked project conversation are not present in this checkout.
- `backend/.env` was created from `.env.example`. It contains a locally generated application auth secret, but the Nexus API key is blank and the database URL still has its example password placeholder. `.env` is ignored by Git. `OPENAI_API_KEY` is unset in the current process and absent from `backend/.env`. No Nexus calls were made in this recheck; configure working Nexus and database access locally before live evaluation, and never share secret values.
- `evidence/audio/AUD-001-synthetic.wav` is present and passes backend upload validation. It is an 8.5-second locally synthesized training sample, not a volunteer recording, so it does not satisfy the capstone's captured/naturally recorded media target. `evidence/images/IMG-001-synthetic-illustration.png` is a locally drawn 1280×960 raster illustration of a flooded road with no visible people; it is useful for a synthetic smoke test but is not a photograph or field-performance evidence. No Nexus inference has been run because `NEXUS_API_KEY` is blank.
- `RELIEFOPS_MYSQL_TEST_URL` is not set in this environment. The recorded disposable-schema concurrency rehearsal below is historical evidence; this recheck did not connect to MySQL.

## Prior MySQL and media evidence

The evaluation `evidence/` directory was empty during the earlier 2026-11-14 check. That checkout contained one image and one audio file under `backend/uploads/`, but their capture/recording provenance and case labels were undocumented. They were not counted as captured/licensed evaluation evidence. Those media files are absent from the current checkout.

The earlier handoff recorded deferred Nexus testing and an `AuthenticationError` from a metadata-only model-list check. No inference endpoint was called in that run. The guarded MySQL runner passed against the configured disposable schema and removed its migrated tables and synthetic records; see `eval/results/mysql_concurrency_latest.json`. The downgrade's MySQL-required-index issue found on the first run was fixed by dropping tables directly instead of explicitly dropping their indexes first.

The older media inventory was inspected without moving or copying user files. The PNG was a flooded-traffic image candidate, but provenance was unknown; the MP3's content and recording provenance were unknown. Neither could be classified as captured/licensed/volunteer-recorded evaluation evidence on that basis alone.

## Run locally

Backend (from `backend/`):

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
.\.venv\Scripts\python.exe -m pytest -q
```

Frontend (from `frontend/`):

```powershell
npm install
npm run dev
```

For a fresh database, configure the backend `.env` locally, set `AUTO_CREATE_TABLES=false`, then run `.\.venv\Scripts\alembic.exe upgrade head` from `backend/`. Never share `.env` or include it in an archive.
