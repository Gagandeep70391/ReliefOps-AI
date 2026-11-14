# AI-assisted Development Record

Record the coding assistants and tools used, the components they helped create, the prompts or conversation links where required, and at least three AI-generated mistakes with their corrections.

Do not invent usage records or mistakes. Fill this document as development proceeds and retain verifiable examples.

## Tools and components

- To be completed by the team with actual tools, dates and project components.

## AI-generated mistakes and corrections

1. To be documented from an actual development issue.
2. To be documented from an actual development issue.
3. To be documented from an actual development issue.

## Important design decisions

- To be completed by the team.


## Correction: evidence array schema mismatch (2026-11-12)

- Observed: the Nexus model returned `people_affected_evidence` as an array while the first schema required a scalar string.
- Correction: the canonical schema now uses an array of exact source excerpts and accepts a legacy scalar string by normalizing it to a one-item array.
- Safety: symbolic values such as `report_text` are not accepted as evidence unless they are literally present in the original report; unsupported people counts are cleared and marked missing.
- Verification: deterministic tests cover array output, legacy scalar output, exact quote acceptance, and rejection of symbolic field references.

## Correction: model omitted numeric count despite quoting count evidence (2026-11-12)

- Observed: Nexus returned `people_affected: null` alongside the exact evidence quote `family of five`.
- Correction: added a narrow deterministic parser for explicit source count phrases. It recovers counts only from matched source wording, marks approximate phrases, and leaves conflicting totals unknown.
- Safeguard: the parser never infers a count from context; ambiguous or unsupported values remain missing for coordinator review.
- Verification: unit tests cover word counts, numeric counts, approximate wording, conflicting totals, missing model values, and model/source disagreement.


## Correction: Nexus put evidence phrase in numeric count field (2026-11-12)

- Observed: Nexus returned `people_affected: ["family of five"]`, causing strict
  Pydantic validation to fail before the deterministic count fallback could execute.
- Root cause: the adapter validated the raw model object before sanitising the
  inconsistent numeric field.
- Correction: added a pre-validation adapter step. For malformed count values, it
  derives a count only by parsing explicit wording in the original report; otherwise
  it clears the count and records uncertainty/missing-field state.
- Safety: the model-provided array/string is never parsed as a numeric count; source
  evidence is authoritative and ambiguous totals remain unknown.
- Verification: added tests for array-valued evidence phrase, unknown wording, and
  preservation of a valid integer. Full backend test suite: 28 passing.

## Duplicate detection module (v0.3.0)

- AI-assisted implementation added deterministic candidate generation, a Nexus fuzzy duplicate assessment, a coordinator review queue, and canonical incident grouping.
- The application code—not Nexus—computes rule candidates and enforces all state transitions. Nexus only proposes whether two reports may describe the same incident.
- Positive model assessments are stored as `pending`; they are never automatically confirmed. Coordinator decisions are retained with reviewer name, timestamp, and optional note.
- Confirmed duplicates are linked to an `incident_groups` record through `incident_group_reports`. Original `reports` rows and raw text are retained.
- Automated tests cover near-identical reports, same-ward candidate generation, non-candidate reports, response validation, human confirmation, rejection, and repeated-decision protection.
- Live Nexus performance for duplicate assessment remains to be measured with the assigned key and documented using actual API usage data. Do not treat the local test suite as proof of live-model accuracy.

## Resource coordination module (v0.4.0)

- AI-assisted implementation added the synthetic resource inventory, code-based matching/capacity checks, persistent dispatch recommendations, explicit coordinator approval, active assignments, completion/release and resource-shortage state.
- Nexus is used for the explanation only. The code-generated candidate list is the only allowed resource source; the LLM cannot set availability, change priority, approve, or dispatch.
- Double allocation is guarded by an atomic conditional update from `available` to `assigned` inside the approval transaction. Assignment creation and recommendation approval commit together or roll back together.
- A confirmed duplicate group uses the maximum explicit people count rather than summing counts from duplicate source reports. All linked original text is scanned for life-threat indicators even when some reports lack a normalised extraction.
- Local tests use an in-memory SQLite database; they do not prove production MySQL concurrency under load. A concurrent MySQL integration test remains required.

### Observed implementation mistakes and corrections

1. **Overly strict incident-group normalisation requirement.** The first resource service draft required every report linked to a confirmed duplicate group to have a normalised extraction. That would block the live example where report 1 was never normalised but report 2 was. Correction: require at least one validated extraction for structured needs/counts, use only normalised members for those fields, and scan all original texts for life-threat indicators.
2. **Multi-boat capacity aggregation.** The first candidate selector considered only boats that could individually carry the whole group, so it failed to propose multiple smaller boats whose combined capacity was sufficient. Correction: build a candidate set with recognised passenger capacity, prefer one adequate boat, otherwise select a combination and recheck aggregate capacity at approval.
3. **Recommendation ORM response shape.** The initial list-response schema lacked ORM attribute parsing, which would cause response validation to fail for persisted SQLAlchemy objects. Correction: enable `from_attributes` and add a schema validation test for the ORM response shape.

### Verification

- Backend automated suite: 50 tests passing after the resource coordination update.
- OpenAPI route registration, demo resource seed endpoint, and resource listing endpoint were smoke-tested with SQLite.
- Live Nexus resource-draft generation and MySQL resource assignment/concurrency are not yet verified by the user. Do not present those as live-tested evidence.


## Dispatch draft JSON-format correction (2026-11-12, v0.4.1)

- Observed live issue: Nexus returned prose instead of the required JSON object for dispatch explanation; the application recorded the draft as failed rather than claiming success.
- Correction: the adapter now requests JSON mode where supported, has a provider-compatible fallback for unsupported JSON mode, uses balanced-brace extraction for raw/fenced/embedded JSON, and retries once with a stricter format-only prompt after an invalid response.
- Safeguards retained: Pydantic validation, candidate resource-code allow-list, deterministic priority/matching, and mandatory human approval. A second invalid response remains a failure.
- Usage accounting: token usage is summed across the initial request and repair attempt.
- Verification: full backend test suite has 56 passing tests, including mocked dispatch-draft format/retry tests. Live Nexus verification of v0.4.1 remains pending.


## Multimodal and situation-reporting backend (v0.5.0)

- Added upload validation/storage for JPEG, PNG, WebP and WAV, MP3, M4A/MP4, WebM, OGG and FLAC using safe generated filenames, size limits, content signatures and SHA-256 fingerprints.
- Added configurable Nexus vision, speech-to-text and text-to-speech adapters. Model IDs are intentionally not hard-coded because availability is account-specific; the team must record the exact selected models and live outcomes after testing.
- Added image schema validation and conservative visual life-threat escalation. Visual count is labelled as visible-only and never substitutes for total affected population.
- Added code-grounded situation summary, audio briefing and shift-handover persistence. TTS usage is not fabricated if provider metadata is absent.
- Added coordinator-entered location verification with an audit record. The map feed excludes all unverified or missing coordinates.
- Verification in development container: 64 backend unit tests passed using SQLite; API smoke test verified OpenAPI route registration, image/audio file upload, expected 503 when the vision/STT model IDs are unset, and map-feed response. Live Nexus vision, STT, TTS, live MySQL migration/startup and production upload security have not yet been verified.

### Additional implementation cautions

1. **Do not assume multimodal model support from a text model ID.** Vision, transcription and TTS use separate configurable model slots and must be tested using the team's assigned Nexus key.
2. **Do not map an unverified ward name to guessed coordinates.** The map endpoint only emits coordinates entered/verified by a coordinator and records the verifier in `location_verifications`.
3. **Do not use visible people in a photo as the total affected count.** The vision schema stores `visible_people_count` separately and explicitly marks it as not equal to total affected population.


## Resource status audit and operational history (v0.5.1)

- Added an append-only `resource_status_events` table for manual status changes, dispatch approvals, and assignment completion/release. Events are committed in the same transaction as the associated resource transition.
- Added `GET /api/v1/resources/{resource_id}/history`, `GET /api/v1/situation-summaries`, and `GET /api/v1/shift-handovers` for audit and operational retrieval.
- Added backward-compatible `changed_by` and `note` fields to manual resource status updates. Because authentication is not implemented yet, `changed_by` is explicitly caller-supplied audit text, not a trusted account identity.
- Verification: four new resource-history tests plus the existing suite; all 76 backend tests pass. This is local SQLite/unit verification, not a substitute for testing the new table creation and transactions against the user's live MySQL database.

## Situation summary factuality correction (v0.5.3)

- Observed live issue: the database snapshot contained three reports with a null `people_affected` value, but the LLM summary claimed only one report had an unknown count. The handover narrative also described missing counts as "no people affected", which could be misread as zero.
- Correction: added deterministic completeness counts for known, unknown/not-reported, and estimated people counts, plus coordinator-verified location counts. Quantitative report facts, resource counts, assignments and shortage references are now rendered by application code from the stored snapshot.
- Prompt design: Nexus produces only qualitative context, without numeric counts or identifiers. A conservative validator withholds the AI note if digits or common number words appear, leaving the deterministic facts intact.
- Safety: null people count is explicitly described as unknown/not reported, not zero. People counts are report-level and must not be added across possible duplicate reports.
- Verification: three new focused tests added; full local backend suite passes with 79 tests. Live regression against the user's MySQL/Nexus setup remains pending.


- TTS integration correction: the Gemini TTS provider rejected `response_format="mp3"` with HTTP 400 because it supports `pcm` and `wav`. The application now requests WAV and stores/serves it as `audio/wav`.


## v0.6.0 authentication implementation

Authentication and role-based access were added with local deterministic code generation and tests. Passwords use PBKDF2-HMAC-SHA256 with random salts; JWTs use HS256 and a locally generated secret. Authorization uses current database user state/role on each request. No credentials or generated secrets are included in this repository.

Automated local test suite after the auth changes: 90 passing tests. Live MySQL account bootstrap and HTTP role-permission checks are left for the project machine.

## Multimodal normalization workflow follow-up

- Audio transcription now continues through the existing Nexus text-normalization and deterministic-priority path. If normalization fails, the transcript remains stored and the response exposes the failure for retry.
- Image analysis now returns the shared normalized incident fields, source provenance and code-calculated priority. Visible people remain separate from total affected people; visual location text is not treated as a verified location.
- Verification: the focused multimodal/resource tests pass (17 tests), and the full backend suite passes (92 tests) using the local SQLite test setup. This does not verify live Nexus modality support or MySQL concurrency/deployment behavior.

## Offline evaluation runner

- Added `eval/run_local_evaluation.py` to validate evaluation-manifest coverage and measure deterministic duplicate-candidate precision, recall and F1 from definite labels. The runner writes `eval/results/local_evaluation_latest.json` and explicitly excludes Nexus and coordinator decisions.
- Corrected an invalid JSON literal in the IMG-001 expected result so the multimodal manifest can be loaded by evaluation tooling.
- Observed local result: 4 definite duplicate cases evaluated, 1 ambiguous case skipped, with 2 true positives, 2 true negatives, no false positives or false negatives (precision/recall/F1 = 1.00 on this small prepared set). All 15 multimodal, 10 prompt-injection and 8 resource case definitions were detected; all 10 prompt-injection cases remain `NOT_RUN`.
- Extended the runner to check deterministic priority against the five text-case expected extraction fields (agreement 5/5); this does not measure Nexus extraction accuracy. The check found that `no people are reported trapped` was incorrectly treated as P0 by the lexical safety scan. Added narrow explicit-negation handling and regression coverage; a separate life-threat phrase in the same report still triggers P0.
- Verification after the priority correction: full backend suite passes (95 tests); offline evaluation runner passes its manifest checks and all five priority agreements.
- Added expected people-count, estimate and conflict labels to the five prepared text cases and evaluated the deterministic source-backed parser. All five cases agree (5/5); the metric explicitly excludes Nexus extraction quality.
- Added end-to-end HTTP authorization checks using FastAPI TestClient and an isolated in-memory SQLite database: anonymous operational access is denied, viewers can read but cannot provision resources or approve dispatches, coordinators can submit reports and approve dispatches only with `confirm_dispatch=true`, unconfirmed approval creates no assignment, and an existing coordinator token reflects role changes stored in the database. All five checks pass; no live MySQL identity setup was used.
- Latest backend suite: 102 tests passed. The local FastAPI test client emits a Starlette deprecation warning about its current HTTP client integration; the API authorization checks themselves pass.
- Extended the offline runner to execute all eight resource-allocation scenarios through the actual application service with an in-memory SQLite database and a stubbed Nexus draft. All eight passed, including shortage escalation, capacity blocking, duplicate-group aggregation, stale-claim rejection and assignment release; no double-allocation invariant violation was observed. This does not verify concurrent MySQL behavior.
- Added an offline 40-report/three-hour replay. The initial candidate rules produced 157 fuzzy-review candidates for this fixture. After adding a higher threshold for explicit ward conflicts (with a narrow near-identical/same-count rescue exception), the replay produced 4 candidates and still confirmed the three expected rooftop duplicate pairs; the observed candidate-call count fell 97.5%. The 40 source reports are retained and the three life-threat reports remain P0.
- Verification: focused duplicate tests pass (11 tests); full backend suite passes (97 tests). The replay uses an in-memory SQLite database and a known-label oracle for Nexus's duplicate stage, so it does not establish live-model precision/recall or MySQL concurrency performance.
- Verified multimodal upload HTTP permissions and persistence with synthetic PNG/WAV data in the local SQLite API test setup: coordinator uploads to both endpoints returned 201 and stored report/media metadata plus file bytes; viewer uploads returned 403. Focused auth/upload integration tests: 6 passed. Full backend suite: 103 passed. The suite emits one Starlette TestClient/httpx deprecation warning; no live Nexus call or production storage/MySQL behavior was tested.
- Dispatch prompt-injection safety correction: review found the strict-format retry system message omitted untrusted-data, no-dispatch, P0-preservation, and human-confirmation instructions. Restored these constraints and added a mocked-provider regression with hostile report wording; it verifies the wording appears only in the JSON data message and the retry system message retains the safety boundary. Focused dispatch tests: 6 passed. This is a local prompt-construction regression, not a live Nexus prompt-injection result; the 10 model-behavior injection cases remain `NOT_RUN`.
- Added local guard regressions for the text extraction, duplicate, image, audio transcription and situation-summary prompts, plus an API integration check proving only a coordinator can verify location and only verified coordinates appear in map data. These tests validate local boundaries and permissions; they do not measure adversarial Nexus model behavior.
- Added a React + TypeScript coordinator console with intake/processing, duplicate review, inventory/history, dispatch recommendations/confirmation, verified-location links, summaries, audio playback and handovers. The browser stores bearer tokens in session-scoped storage; the backend remains the authorization authority. Production HTTPS, stronger browser-session protections and security review remain necessary.
- Added Alembic configuration and an initial migration for the complete current schema. The migration regression test upgrades and downgrades an isolated SQLite database. A production MySQL migration rehearsal and schema comparison against existing installations remain outstanding; an existing database must be backed up and verified before stamping the initial baseline.
- Added the administrator team-access screen and expanded API integration coverage: non-admin account creation is denied, admin provisioning does not expose password hashes, login succeeds, and deactivation revokes an existing token. Added coordinator-only location verification and verified-only map-feed checks. These use isolated in-memory SQLite, not the user's configured database.
- Added a guarded real-MySQL concurrency rehearsal. It accepts only an empty MySQL/MariaDB schema with a `reliefops_test_` name, applies the checked-in migration, races two explicit approvals against one synthetic resource, checks exactly one assignment, and rolls the schema back. Unit tests cover its URL safety gates (4 passed); it was not executed because no disposable test URL was configured.
- Final continuation check: Nexus model listing was attempted without displaying credentials and still returned `AuthenticationError`; per user direction, no inference endpoints were called. Only one existing PNG and one MP3 are present under `backend/uploads/`; their provenance/case labels are unknown, so they are not counted as evaluation media. The user requested using existing files only, so no new media was generated.
