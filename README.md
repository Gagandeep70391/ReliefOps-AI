# ReliefOps AI

**AI-powered Disaster Relief Situation Reporting & Resource Coordination**

ReliefOps AI is a multimodal control-room application for collecting disaster reports, identifying possible duplicates, prioritising incidents through transparent rules, matching requests to available resources, and supporting human-approved dispatch.

## Project status

The project includes a FastAPI/MySQL backend and a React + TypeScript operations console. It supports text/image/audio report intake, Nexus extraction and summaries, transparent code-based priority/resource matching, coordinator duplicate review, explicit human-confirmed dispatch, resource audit history, verified-location map data, authentication and role-based access with admin account management. Schema changes are managed with Alembic. Nexus models still require successful live verification with the assigned account; production deployment, load/concurrency testing and operational/domain review remain outstanding.

## Repository layout

```text
ReliefOps-AI/
├── backend/
│   ├── app/
│   ├── tests/
│   ├── migrations/
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   └── package.json
├── docs/
├── DESIGN.md
└── README.md
```

See [backend/README.md](backend/README.md) for local setup and API testing. `DESIGN.md` is a draft for mentor review and approval.

See [docs/FINAL_HANDOFF.md](docs/FINAL_HANDOFF.md) for current implementation status, verification metrics and remaining live-evaluation/deployment gates.

## Operations console

The `frontend` folder contains the authenticated React operations console. It provides report intake and processing, duplicate confirmation, resource status and history, dispatch draft review and explicit coordinator approval, situation summaries, audio playback and shift handover. Viewers see read-only controls; the backend remains the authority for every permission and safety invariant.

```powershell
cd frontend
npm install
npm run dev
```

Copy `frontend/.env.example` to `frontend/.env.local` only if the API is not at `http://127.0.0.1:8000/api/v1`. Build with `npm run build`.

## Database schema migrations

Fresh databases can be created with `cd backend; .\.venv\Scripts\alembic.exe upgrade head`. For an existing database created by the earlier development `create_all` workflow, back it up and compare its tables/columns/indexes with the initial migration before using `alembic stamp head`; stamping records the baseline and does not change data. Set `AUTO_CREATE_TABLES=false` when using migrations. Never run a baseline operation against a database whose schema has not been verified.

## Current API milestone

- `POST /api/v1/reports` stores immutable original report evidence.
- `GET /api/v1/reports` lists stored reports (bearer token required).
- `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, and admin-only `/api/v1/auth/users` provide authenticated coordinator/viewer accounts.
- `POST /api/v1/reports/{id}/normalize` uses the configured Nexus text model, validates extracted incident JSON, and calculates priority in Python.
- `POST /api/v1/reports/{id}/find-duplicates` uses rule-based candidate matching plus Nexus fuzzy assessment; coordinator confirmation is required to create a canonical group.
- `POST /api/v1/resources/seed-demo` creates an idempotent synthetic inventory.
- `POST /api/v1/dispatch-recommendations` uses code to calculate resource candidates and Nexus to draft explanatory text.
- `POST /api/v1/dispatch-recommendations/{id}/approve` requires explicit coordinator confirmation and atomically claims resources.
- P0 life-threat indicators in any original source in a confirmed group override lower priority rules and trigger explicit shortage escalation when suitable rescue resources are unavailable.
- `POST /api/v1/reports/upload-image` and `/upload-audio` persist validated media files and immutable report metadata.
- `POST /api/v1/reports/{id}/analyze-image` routes image evidence through a configured Nexus vision model and returns the shared incident fields, source provenance and code-calculated priority; visible people are never treated as the total affected population, and visual location text remains unverified.
- `POST /api/v1/reports/{id}/transcribe-audio` routes audio through a configured Nexus speech-to-text model, stores the transcript, then runs Nexus normalization and deterministic priority calculation. If normalization fails, the response preserves the transcript and reports the failure for retry.
- `POST /api/v1/situation-summaries` creates a Nexus text situation summary from a code-generated database snapshot; `POST /api/v1/situation-summaries/{id}/audio` creates a Nexus TTS briefing.
- `POST /api/v1/shift-handovers` records a handover with a generated summary. `GET /api/v1/situation/map-data` returns only coordinator-verified coordinate pins.

See [backend/README.md](backend/README.md) for setup and verification steps.

## Safety principles

- Nexus AI is accessed only from the backend.
- Priority calculations and resource feasibility are enforced in application code.
- Life-threat indicators are never automatically downgraded.
- Duplicate matches require coordinator confirmation.
- Dispatch always requires explicit coordinator approval.
- A resource cannot be actively assigned to two open incidents.
- Unknown locations and missing facts are not invented.


### Normalisation schema compatibility update (v0.2.1)

`people_affected_evidence` is represented as a list of exact source excerpts. The backend accepts a scalar string from older or inconsistent model responses by converting it to a one-item list, then checks every excerpt against the original report. A symbolic reference such as `report_text` is not accepted as evidence unless those literal characters occur in the report.


### Explicit people-count recovery (v0.2.2)

A live normalisation response returned a valid evidence quote (`family of five`) but left `people_affected` null. The backend now runs a narrow deterministic parser against the original report for explicit total-count expressions such as `family of five` and `20 people`. Approximate phrases are flagged with `people_affected_is_estimate`; conflicting counts stay unknown and require review. This parser does not infer from context.


### Nexus numeric-field compatibility fix (v0.2.3)

A live Nexus response placed the evidence phrase `family of five` in the numeric
`people_affected` field as an array. Before Pydantic validation, the backend now
checks the original report with the deterministic people-count parser. It converts
the field only when an explicit count pattern is found in the original source;
otherwise it sets the count to unknown, records an uncertainty, and requests review.
The model-provided phrase itself is never interpreted as a number.

### Duplicate detection and coordinator review (v0.3.0)

- `POST /api/v1/reports/{id}/find-duplicates` applies deterministic candidate rules to reports received within the selected time window, then asks the configured Nexus text model to assess candidate pairs.
- `GET /api/v1/duplicate-reviews?status=pending` lists suggestions awaiting coordinator review.
- `PATCH /api/v1/duplicate-reviews/{review_id}` accepts `confirm_duplicate` or `keep_separate`, records the reviewer and optional note, and prevents a second decision.
- `GET /api/v1/incident-groups` lists canonical groups created from coordinator-confirmed duplicate reports.

The LLM cannot confirm a duplicate. A confirmed group retains links to all original report rows. The initial duplicate rules are candidate-generation heuristics and require evaluation for precision/recall using the project's synthetic test set. The current review API accepts a reviewer name; authenticated user identity and role-based access control are still a required hardening step before real-world use.

### Resource matching and coordinator-approved dispatch (v0.4.0)

- `POST /api/v1/resources/seed-demo` idempotently creates synthetic boats, water tankers, medical teams and a food vehicle.
- `GET /api/v1/resources` lists operational status; status changes cannot manually mark a resource as assigned.
- `POST /api/v1/dispatch-recommendations` takes one `report_id` or confirmed `incident_group_id`, combines structured needs, applies priority safety checks, and matches needs against currently available resources.
- A Nexus text model drafts the dispatch explanation and assumptions using only code-generated candidate data. The model cannot select outside the candidate list or make assignments.
- A P0 incident with no suitable available resource is explicitly stored as `resource_shortage` with `escalation_required=true`; it is not silently placed in the ordinary pending state.
- `POST /api/v1/dispatch-recommendations/{id}/approve` requires `confirm_dispatch=true`, coordinator identity text, suitable selected resource IDs and any required capacity override explanation.
- Assignments use an atomic conditional database update to change a resource from `available` to `assigned`. A second concurrent/stale approval cannot claim that resource.
- `POST /api/v1/dispatch-assignments/{id}/complete` closes an assignment and releases the resource.

The backend test suite includes resource seeding, capacity matching, duplicate-group people-count handling, explicit shortage escalation, coordinator approval, double-allocation prevention, resource release, authentication/role checks and SQLite migration coverage.


## v0.4.1 dispatch-draft reliability update

The dispatch explanation adapter now requests provider JSON mode where available, falls back when the provider does not support JSON mode, accepts raw/fenced/embedded JSON, and performs one strict-format retry after invalid output. It sums token usage across attempts and fails visibly if the final output does not validate. This does not change deterministic resource matching or coordinator approval rules. Local backend suite: 56 passing tests. The updated retry path still requires live verification with the team's Nexus account.


## v0.5.0 multimodal and situation-reporting backend

- Added validated image/audio multipart upload with content-signature checks, size limits, generated storage names, SHA-256 fingerprints and original source retention.
- Added Nexus vision analysis with a strict schema, prompt-injection/data-separation instructions, visible-person count kept separate from total affected count, no inferred coordinates, and conservative P0 escalation when the image suggests immediate physical danger.
- Added Nexus speech-to-text transcription; transcripts are stored as untrusted report text and can then use the existing normalisation flow.
- Added code-generated situation snapshots, Nexus text situation summaries, Nexus text-to-speech audio briefing generation/download, and shift-handover records.
- Added coordinator-entered location verification with an audit row; the map feed returns only verified coordinates and lists all other reports as unmapped.
- Added AI capability configuration and account model-list endpoints. Never expose the Nexus key in the response.
- Vision, STT and TTS model IDs are blank by default and must be filled with models confirmed for the team's assigned Nexus key. A configured model ID is not considered verified until the corresponding live operation succeeds.
- Local verification: backend unit suite and API smoke tests run with SQLite; live vision, STT, TTS and MySQL deployment verification remain pending.


## v0.5.1 backend additions

- Resource status transitions are recorded in an append-only `resource_status_events` table, including the previous/new status, caller-supplied actor label, note, source, and timestamp. The actor label is audit metadata only; it is not proof of authenticated identity.
- Dispatch approval and assignment completion now create resource status history rows in the same database transaction as their status changes.
- Added resource status history retrieval at `GET /api/v1/resources/{resource_id}/history`.
- Added collection retrieval at `GET /api/v1/situation-summaries` and `GET /api/v1/shift-handovers`.
- Voice transcription remains deferred because the assigned Nexus Whisper route currently returns an authentication error. Vision analysis remains blocked by provider credit exhaustion. These are reported as incomplete, not simulated.

## v0.6.0 situation-summary factuality safeguards

- Added deterministic people-count completeness and location-verification counts to each database snapshot.
- Situation summaries now include a code-rendered `Verified control-room facts` section for report totals, priority breakdown, known/unknown/estimated people counts, location verification, resource status, open assignments, pending duplicate reviews, and shortage recommendations.
- Nexus is restricted to a qualitative context note. If its output contains digits or common number words, the AI note is withheld rather than allowing a conflicting count to reach coordinators.
- The report-level facts explicitly state that an unknown affected-person count is not zero and that people counts must not be summed across possible duplicates.
- This correction addresses a live summary discrepancy: the database snapshot had three reports with unknown people counts, while the model narrative said one. The handover phrase "no people affected" is replaced by precise "unknown/not reported" wording in the verified block.
- Local backend suite before the authentication release: 79 tests passing. Existing user MySQL and Nexus summary operation still need a v0.6.0 live regression test.


### TTS audio format compatibility (v0.6.0)

The configured `gemini-2.5-flash-tts` Nexus model accepts `wav` or `pcm` response formats, not `mp3`. ReliefOps requests WAV, stores generated files with a `.wav` extension, and serves them as `audio/wav`. This avoids asking the provider to generate an unsupported MP3 payload.


## v0.6.0 authentication and role-based access

- Added an append-only users identity base with active flag, role and password hash; user passwords are never returned by API responses.
- Added local one-time bootstrap command `python -m app.cli create-admin`; no public signup or default credentials.
- Added OAuth2 password-form login at `POST /api/v1/auth/login`, JWT bearer tokens, `/auth/me`, password change, and admin-only account provisioning/deactivation.
- Roles: `admin` (all actions/user administration), `coordinator` (operational intake/review/dispatch/handover actions), and `viewer` (read-only).
- All `/api/v1` operational routers require authentication; health and root info remain public. Role is read from MySQL on each request. Deactivated users are rejected; password changes invalidate existing tokens using a token-version field.
- Audit actor fields for approvals, duplicate reviews, resource status changes, summaries, location verification and outgoing handovers now use the authenticated user's email rather than caller-supplied identity text.
- Existing data tables are preserved by the development `create_all` path. Alembic migrations now provide a managed fresh-database schema path; existing installations must be backed up and schema-compared before stamping the baseline. HTTPS, rate limiting, secret rotation and an independent security review are still required before production.


### v0.6.0 authentication release verification
The updated local suite contains 90 passing tests. Live Windows/MySQL bootstrap, login, role permissions and existing endpoint regression checks remain to be completed after installing the release.
