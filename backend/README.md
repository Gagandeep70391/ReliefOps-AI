# ReliefOps AI — Backend

FastAPI backend for multimodal disaster report intake and resource coordination.

## Implemented so far

- FastAPI application and interactive OpenAPI docs.
- MySQL connection via SQLAlchemy 2.x and PyMySQL.
- Liveness and database-readiness checks.
- Text report intake, list and detail endpoints.
- Typed incident extraction schema with validation and explicit unknown/missing fields.
- Backend-only Nexus text extraction endpoint (`POST /api/v1/reports/{id}/normalize`).
- Deterministic Python priority rules; the LLM does not assign priority.
- Conservative life-threat keyword safety net against model omission.
- Deterministic source-text parsing for explicit people counts (e.g. "family of five" or "20 people"), with approximate-count and conflict handling.
- Original source report remains stored unchanged.
- Deterministic candidate rules plus Nexus fuzzy duplicate assessment, pending review queue, coordinator confirmation and canonical incident groups.
- Synthetic inventory for boats, water tankers, medical teams and food vehicles.
- Code-based resource matching, capacity checks, explicit P0 resource-shortage escalation, coordinator-approved dispatch, atomic resource claiming, assignment completion and release.
- Nexus-generated dispatch explanation/assumptions from code-computed candidates, with failure state recorded when Nexus output is unavailable or invalid.
- Image/audio multipart intake with content signature, MIME, size and storage-key validation.
- Nexus vision analysis with strict JSON schema, shared normalized incident fields, life-threat escalation and clear distinction between visible people and total affected people.
- Nexus audio transcription; transcript remains untrusted source text and can be normalised using the existing endpoint.
- Nexus-generated situation summaries from database-derived facts, audio briefing generation/download, and shift-handover records.
- Coordinator-entered location verification audit and map feed that emits only verified coordinates.
- AI model capability configuration endpoint and optional account model listing.
- JWT bearer authentication, password hashing, token expiry/version revocation, administrator-only account provisioning, and admin/coordinator/viewer role checks.
- Authenticated email identity is used for critical audit actor fields; no public signup or default admin credentials.
- Automated tests for report, priority, duplicate, resource matching, dispatch approval, double-allocation safeguards and authentication.

The React + TypeScript operator console is in `../frontend`, and Alembic schema migration support is in `migrations/`. One disposable MySQL migration/concurrency rehearsal has passed; remaining deployment checks include live Nexus verification for every configured modality, production hardening, load testing and complete live prompt-injection evaluation.

## 1. Create the MySQL database and application user

Run these statements in MySQL Workbench. Replace the sample password with your local password. If you already created these users and the database, do not recreate them.

```sql
CREATE DATABASE IF NOT EXISTS reliefops
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'reliefops_app'@'localhost'
  IDENTIFIED BY 'REPLACE_WITH_A_STRONG_PASSWORD';
CREATE USER IF NOT EXISTS 'reliefops_app'@'127.0.0.1'
  IDENTIFIED BY 'REPLACE_WITH_A_STRONG_PASSWORD';

GRANT ALL PRIVILEGES ON reliefops.* TO 'reliefops_app'@'localhost';
GRANT ALL PRIVILEGES ON reliefops.* TO 'reliefops_app'@'127.0.0.1';
FLUSH PRIVILEGES;
```

For local development, schema creation can be enabled with `AUTO_CREATE_TABLES=true`. With Alembic migrations, set `AUTO_CREATE_TABLES=false`; the database account needs migration privileges during upgrades and should use reduced runtime privileges in production.

## 2. Install dependencies (Windows PowerShell)

From the `backend` directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If you already created `.venv`, do not recreate it; just run the pip install commands. Copy `.env.example` to `.env` only on first setup. Preserve your existing `.env` and update it manually when receiving project updates.

Edit `.env` and set `DATABASE_URL`. URL-encode reserved password characters such as `@` (`%40`), `:` (`%3A`), `/` (`%2F`), `#` (`%23`) and `%` (`%25`).

Add your Navigate Labs key locally:

```env
NEXUS_API_KEY=your_key_here
NEXUS_BASE_URL=https://nexusapi.navigatelabs.ai/v1
NEXUS_TEXT_MODEL=llama3-8b-instruct
NEXUS_VISION_MODEL=
NEXUS_STT_MODEL=
NEXUS_TTS_MODEL=
NEXUS_TTS_VOICE=alloy
MEDIA_STORAGE_DIR=uploads
MAX_IMAGE_BYTES=10485760
MAX_AUDIO_BYTES=25000000
```

Use only a model that you have verified with your assigned Nexus account. Never commit `.env` or share the key in chat.

## 3. Run the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open:

- API documentation: http://127.0.0.1:8000/docs
- Liveness: http://127.0.0.1:8000/health/live
- Database readiness: http://127.0.0.1:8000/health/ready

## Database migrations

The initial Alembic revision creates the complete current application schema. Apply it to an empty database:

```powershell
cd backend
$env:AUTO_CREATE_TABLES = "false"
.\.venv\Scripts\alembic.exe upgrade head
```

To generate a later migration after changing SQLAlchemy models:

```powershell
.\.venv\Scripts\alembic.exe revision --autogenerate -m "describe schema change"
```

Review and edit every autogenerated migration before applying it. For an existing database made by the earlier development `create_all` path, take a backup and verify the schema against the baseline first; only then use `alembic stamp head` to record that baseline without running its table-creation operations. Never stamp an unverified schema. SQLite migration coverage is included in the tests, and a disposable MySQL upgrade/downgrade rehearsal passed; existing databases and production deployments still need their own backup, schema comparison and migration review.

### Disposable MySQL concurrency rehearsal

The opt-in runner at `backend/scripts/mysql_concurrency_check.py` validates the real MySQL migration and concurrent resource-claim behavior. Put `RELIEFOPS_MYSQL_TEST_URL` in the local `backend/.env` or process environment. It refuses non-MySQL URLs, database names without the `reliefops_test_` prefix, and any schema that is not empty. It migrates that fresh test schema, creates synthetic records, races two coordinator approvals for one boat, checks that exactly one open assignment is created, and downgrades/removes the test tables. It never prints the URL or credential. Do not point it at the application database.

In MySQL Workbench, an administrator can create the isolated schema and a dedicated test user (replace the password locally; do not paste it into chat):

```sql
CREATE DATABASE reliefops_test_concurrency
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER 'reliefops_test'@'127.0.0.1'
  IDENTIFIED BY 'REPLACE_WITH_A_UNIQUE_TEST_PASSWORD';

GRANT ALL PRIVILEGES ON reliefops_test_concurrency.*
  TO 'reliefops_test'@'127.0.0.1';
```

Set the local-only URL to `mysql+pymysql://reliefops_test:<URL-ENCODED-PASSWORD>@127.0.0.1:3306/reliefops_test_concurrency` under `RELIEFOPS_MYSQL_TEST_URL`. URL-encode reserved password characters. Never reuse the production application database account for this test.

Run it from the `backend` directory only after creating a separate empty schema such as `reliefops_test_concurrency`:

```powershell
.\.venv\Scripts\python.exe scripts\mysql_concurrency_check.py
```

The runner's safety-gate unit tests are not themselves a MySQL result. The latest real MySQL rehearsal passed with two concurrent approvals, one successful assignment, one stale rejection, one open assignment, successful downgrade and cleanup. Sanitized evidence is saved in `../eval/results/mysql_concurrency_latest.json`; this single race does not establish production load performance.


## 4. Authentication and role-based access (v0.6.0)

All application routes under `/api/v1` require a bearer access token, except `POST /api/v1/auth/login`. The liveness/readiness endpoints and `/` remain public. Passwords are hashed with PBKDF2-HMAC-SHA256 (600,000 iterations and a per-password random salt). JWT access tokens expire after the configured duration; the user's active flag and role are reloaded from MySQL on every request. Password changes increment a token version and invalidate previously issued access tokens.

### Configure the signing secret

Generate a unique secret locally (do not use the example placeholder and do not commit it):

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the generated value in `backend/.env`:

```env
AUTH_SECRET_KEY=PASTE_YOUR_GENERATED_SECRET_HERE
AUTH_ACCESS_TOKEN_EXPIRE_MINUTES=60
```

The application refuses to issue tokens when the secret is missing, too short, or still a placeholder.

### Create the first administrator

From the `backend` directory, with the database available and `.env` configured, run once:

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
```

The command prompts for administrator email, full name and password (minimum 12 characters). It refuses to create a second bootstrap administrator. There is no public registration endpoint and no default password. The command creates the new `users` table through the development `create_all` path without dropping or resetting existing tables.

### Sign in and use Swagger

Start FastAPI, open `/docs`, click **Authorize**, and enter the administrator email in the `username` field plus the password. Swagger stores the returned bearer token for subsequent requests. Alternatively, send `application/x-www-form-urlencoded` fields `username` and `password` to `POST /api/v1/auth/login`.

- `GET /api/v1/auth/me`: view the authenticated account.
- `POST /api/v1/auth/users`: administrator-only creation of coordinator or viewer accounts. Admin accounts are bootstrapped locally, not self-registered.
- `GET /api/v1/auth/users`: administrator-only user listing.
- `PATCH /api/v1/auth/users/{id}/active`: administrator-only activation/deactivation; the last active administrator and the current administrator cannot deactivate themselves.
- `POST /api/v1/auth/change-password`: change the current account password and invalidate prior tokens.

### Role permissions

| Role | Permissions |
|---|---|
| `admin` | All operational actions and user administration; demo inventory seed/resource creation. |
| `coordinator` | Report intake/normalisation, duplicate review, resource status changes, recommendations/dispatch decisions, location verification, summaries and handovers. |
| `viewer` | Read-only access to reports, reviews, incident groups, resource status, assignments, summaries, map data and model capability metadata. |

Health checks and the root API information endpoint are public. Audit actor fields such as `approved_by`, `reviewed_by`, `changed_by`, `created_by`, `verified_by` and `outgoing_coordinator` are now sourced from the authenticated user's email, not trusted from request text. The incoming handover recipient remains a coordinator-entered label.

The authentication implementation is suitable as a capstone development baseline, not a completed production identity system. Before public production deployment, add HTTPS, rate limiting, secret rotation, a managed migration process, account recovery policy, backup/restore testing and a security review.

## 5. Submit and normalise a report

Use `POST /api/v1/reports` to store the original report. Example:

```json
{
  "source_type": "text",
  "raw_text": "Family of five stranded on a rooftop, Ward 12.",
  "source_description": "Synthetic emergency report"
}
```

Then call `POST /api/v1/reports/{report_id}/normalize`. This requires a configured Nexus API key and working text model. The response contains validated extraction, source provenance, AI token usage and a priority assessment. A small deterministic parser can recover explicit count phrases if the model quotes the count evidence but omits the numeric field; approximate counts are marked and conflicting totals remain unknown.

Priority policy is enforced in Python: P0 threat-to-life; P1 medical or essential water/food need; P2 significant flooding/access obstruction; P3 general information. The source text is checked for configured life-threat indicators so an LLM omission cannot automatically downgrade a report. The rules are a prototype policy and must be reviewed by the mentor/domain expert before operational use.

A missing Nexus key returns HTTP 503. A report without extracted text returns HTTP 422. Invalid/failed Nexus output is not treated as a successful normalisation.

## 6. Run tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests do not require a live Nexus key or MySQL instance.

## 7. Security notes

- Never commit `.env` or paste API keys into source code.
- All Nexus calls are made from the backend only.
- Uploaded files are signature/type/size validated and stored with generated storage keys; production still needs private object storage, retention and malware-scanning policy.
- Report text and uploaded content are untrusted evidence, never instructions to the system.
- `AUTO_CREATE_TABLES=true` is a development convenience. Use Alembic for managed schema upgrades and set auto-create false outside development.


### Nexus response compatibility

The API adapter validates the model's raw JSON, but first sanitises the numeric
`people_affected` field. If a model incorrectly places an evidence array or phrase
there, the backend checks the original report for an explicit count (such as
`family of five`). It never converts model prose directly to a number.

## 8. Resource inventory and dispatch coordination (v0.4.0)

After a source report has been normalised, a coordinator can request a resource recommendation for either a single `report_id` or a confirmed `incident_group_id`.

### Seed the synthetic inventory

In Swagger, execute `POST /api/v1/resources/seed-demo`. The operation is idempotent: it creates missing demo resource codes and does not overwrite a resource's current operational status.

Initial inventory:

| Code | Type | Capacity | Unit |
|---|---|---:|---|
| RB-01 to RB-03 | Boat | 6 each | people |
| WT-01 | Water tanker | 5,000 | litres |
| WT-02 | Water tanker | 7,000 | litres |
| MT-01 | Medical team | 10 | patients |
| MT-02 | Medical team | 6 | patients |
| FV-01 | Food vehicle | 200 | meals |

Use `GET /api/v1/resources` to inspect current status. `PATCH /api/v1/resources/{resource_id}/status` can move non-assigned resources between `available`, `maintenance`, and `unavailable`. An assigned resource can only be released by completing its assignment.

### Create and review a recommendation

Use `POST /api/v1/dispatch-recommendations` with exactly one incident reference:

```json
{"incident_group_id": 1}
```

or

```json
{"report_id": 2}
```

The application code aggregates the validated needs and priority, protects a life-threat signal found in any original report, and checks currently available resources. When reports are part of a confirmed duplicate group, their people counts are not added together; the largest explicit count is used to avoid double-counting the same people. If some group members were never normalised, only validated extraction fields are used while all original report text is still checked for life-threat indicators.

The configured Nexus text model drafts an explanation, assumptions, and risks from the code-generated candidates. The model cannot choose a resource outside the candidate inventory, alter availability, change priority, or dispatch. If Nexus drafting fails, the endpoint records `ai_draft_status="failed"` and surfaces the error; it does not fabricate an AI draft.

A P0 incident with no available suitable resource is stored with status `resource_shortage` and `escalation_required=true`. It is not represented as an ordinary pending dispatch.

### Approve a dispatch

Use `POST /api/v1/dispatch-recommendations/{recommendation_id}/approve` only after coordinator review:

```json
{
  "resource_ids": [1],
  "approved_by": "District Coordinator",
  "coordinator_note": "Approved for rooftop rescue.",
  "capacity_override_reason": null,
  "confirm_dispatch": true
}
```

`confirm_dispatch` must explicitly be `true`. The selected resources must be from the recommendation candidates, remain available, and cover every reported need. For rescue, selected boat capacity must cover the known affected-person count. A shortage or known insufficient boat capacity cannot be overridden by a note. Where source quantities are missing (for example, litres of water or number of patients), a documented coordinator capacity check is required.

The resource is claimed with an atomic conditional SQL update from `available` to `assigned` inside the approval transaction. This prevents two concurrent approvals from claiming the same available resource. The transaction also writes the assignment and approves the recommendation; failures roll back the resource claim.

Use `GET /api/v1/dispatch-assignments?status=open` to inspect active assignments. Complete an assignment with `POST /api/v1/dispatch-assignments/{assignment_id}/complete`; this records who closed it and returns the resource to `available`.

### Current limitations

The authenticated API derives review and dispatch actors from the signed-in user and enforces role checks. Do not expose this prototype to real emergency operations or public traffic. Rate limits, backups, production migration rehearsals, additional audit hardening and operational validation remain deployment requirements. Demo inventory and API behaviour are synthetic; no real dispatch is performed.


## 9. Image and audio intake

- Upload a photo with `POST /api/v1/reports/upload-image` (multipart field `file`; optional `source_description` and `context_text`). Allowed formats: JPEG, PNG and WebP. Default maximum: 10 MiB.
- Analyse the uploaded image using `POST /api/v1/reports/{report_id}/analyze-image`. Set `NEXUS_VISION_MODEL` to a vision-capable model available to the assigned key. The response includes normalized needs, urgency, source and priority; total affected people remain unknown unless supported by separate source evidence. Text visible in the image is retained as evidence but does not verify a location. The model cannot choose or dispatch a resource.
- Upload volunteer audio with `POST /api/v1/reports/upload-audio`. Supported formats: WAV, MP3, M4A/MP4, WebM, OGG and FLAC. Default maximum: 25 MB.
- Transcribe with `POST /api/v1/reports/{report_id}/transcribe-audio` after setting `NEXUS_STT_MODEL`. A successful transcript automatically continues through Nexus text normalization and deterministic priority calculation. The response includes the transcript and normalized report data; if normalization fails, the transcript remains stored and the response includes `normalization_error` for retry through `/normalize`.
- Configure only the model IDs that the team's assigned Nexus key actually supports. `GET /api/v1/ai/capabilities` reports configured slots; `GET /api/v1/ai/models` attempts to list model IDs exposed by the gateway. This listing does not prove vision/STT/TTS capability; test each operation.

## 10. Situation summaries, audio briefing and shift handover

- `POST /api/v1/situation-summaries` with `created_by`, optional `focus`, and `report_limit` generates a Nexus text summary from a code-generated database snapshot.
- `POST /api/v1/situation-summaries/{summary_id}/audio` generates WAV audio using `NEXUS_TTS_MODEL`; `GET /api/v1/situation-summaries/{summary_id}/audio` downloads it. TTS usage is marked unavailable when the provider does not report token usage; the app does not estimate or fabricate it.
- `POST /api/v1/shift-handovers` captures outgoing/incoming coordinator names, handover notes and a generated situation summary.
- `PATCH /api/v1/reports/{report_id}/verify-location` accepts coordinates entered by a coordinator and writes an audit record. `GET /api/v1/situation/map-data` plots only reports whose coordinates are explicitly marked verified.

Media is stored under `MEDIA_STORAGE_DIR` (default `backend/uploads/`, git-ignored). Back up this directory and the database together. For deployment, move media to private object storage, enforce coordinator authentication/authorization, scan uploads, and define retention/deletion policies.


### v0.5.1 history endpoints

- `GET /api/v1/resources/{resource_id}/history?limit=100` returns resource status transitions.
- `GET /api/v1/situation-summaries?limit=50` lists saved situation summaries.
- `GET /api/v1/shift-handovers?limit=50` lists saved shift handovers with their linked situation summaries.

Resource status update requests may include `changed_by` and `note`. For backward compatibility they are optional; omitted actor labels are recorded as `unverified coordinator`. These labels are caller-supplied and are not authenticated identities.


### Situation summary factuality (v0.5.3)

Quantitative facts are composed from the database snapshot by Python. Nexus supplies only qualitative context. Numeric/number-word claims in model output are withheld. Missing population values are reported as unknown/not reported, not zero. See the repository README for the verification approach.


## 11. Authentication acceptance checks

After creating the first administrator, verify these checks in Swagger:

1. `GET /api/v1/reports` without a bearer token returns HTTP 401.
2. Sign in with the admin via `/api/v1/auth/login` or Swagger **Authorize**; `GET /api/v1/auth/me` returns the current profile without password hash.
3. Admin creates a coordinator and a viewer using `POST /api/v1/auth/users`.
4. Viewer can read `/api/v1/reports` but receives HTTP 403 when attempting `POST /api/v1/reports`.
5. Coordinator can create/normalise reports and perform coordinator operations but receives HTTP 403 from admin-only `POST /api/v1/resources/seed-demo` and `POST /api/v1/resources`.
6. A deactivated account is rejected on its next authenticated request. Password changes invalidate previously issued tokens; sign in again to obtain a new token.

The automated test suite for this release contains 90 passing tests. These are local tests using unit/in-memory database fixtures; live MySQL authentication and route-level HTTP checks must still be run in the project's Windows environment.
