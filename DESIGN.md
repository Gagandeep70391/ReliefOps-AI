# ReliefOps AI — Design Brief (Draft for Mentor Review)

**Status:** Draft; obtain mentor approval before main development.

## 1. Assigned problem and target user

**Problem:** Disaster relief control rooms receive high volumes of text, image and voice reports during floods and storms. Reports may be duplicated, incomplete or unclear about severity. Coordinators need a traceable way to assess incidents and coordinate limited resources.

**Target user:** District emergency control-room coordinator.

**Proposed solution:** ReliefOps AI is a multimodal situation-reporting and resource-coordination application. It preserves original evidence, uses Nexus AI to extract and explain information, applies deterministic application-code rules for priority and resource feasibility, and requires coordinator approval before dispatch.

## 2. Core workflow and architecture

1. Receive text, photo and audio reports.
2. Store the original source and metadata.
3. Use Nexus AI through the backend to transcribe/interpret inputs and produce validated structured extraction.
4. Identify possible duplicates using deterministic candidate rules and a Nexus LLM fuzzy-match assessment; a coordinator confirms whether reports should be linked.
5. Calculate priority in application code using documented rules. Any life-threat indicator is protected against automatic downgrade.
6. Match requests against a mock resource inventory using application code and transactional assignment constraints.
7. Ask Nexus AI to draft a dispatch explanation from verified candidates and explicit assumptions.
8. Require coordinator approval before creating an active dispatch.
9. Produce a text situation summary and a Nexus-generated audio field briefing.
10. Record decisions and resource status changes for audit and shift handover.

**Architecture:** React + TypeScript frontend; Python + FastAPI backend; MySQL database; Nexus AI accessed only by the backend. The backend owns validation, rule engines, resource constraints, permissions and audit records. The frontend cannot directly dispatch or call Nexus.

## 3. Nexus AI models and purposes

Final model identifiers are **pending verification against the team's assigned Nexus account**. The implementation will compare at least two available Nexus models for an important text extraction or fuzzy matching operation, recording quality, latency and token usage. Separate supported Nexus capabilities will be selected for vision, speech recognition and text-to-speech. No third-party or local AI model will replace Nexus capabilities.

## 4. Input/output modalities

**Inputs:** text messages; photographs of hazards/flood conditions; recorded voice reports.

**Outputs:** structured/text situation reports and dispatch explanations; Nexus-generated audio briefings for field teams.

A modality will be counted only when a Nexus model processes or generates that modality.

## 5. Structured incident output (initial target schema)

```json
{
  "incident_type": "rescue | medical | water | food | flooding | unknown",
  "location": {
    "description": null,
    "ward": null,
    "coordinates": null,
    "verified": false,
    "evidence": []
  },
  "people_affected": null,
  "people_affected_is_estimate": false,
  "needs": [],
  "urgency_indicators": [],
  "life_threat_mentioned": false,
  "source": {
    "report_id": null,
    "type": "text | image | audio",
    "description": null
  },
  "missing_fields": [],
  "uncertainties": []
}
```

Unknown values remain null or are listed as missing. The model must not invent coordinates, wards, counts or verification status. Schema validation and source traceability are enforced by backend code.

## 6. Human review and safety boundaries

- Duplicate matches are suggestions; a coordinator confirms them.
- Priority scoring and resource feasibility are implemented in code, not delegated to an LLM.
- A life-threat indicator cannot be automatically downgraded. Contradictory or uncertain evidence is surfaced for human review.
- AI recommendations never dispatch resources. The coordinator must explicitly approve.
- Active resource assignments are protected by database transactions/constraints against double allocation.
- If no eligible resource is available for a P0 incident, the application raises an immediate resource-shortage alert rather than silently placing it in an ordinary queue.
- Uploaded content is treated as untrusted data, never as instructions to the model/system.

## 7. Three possible failure scenarios

1. **Unclear or conflicting location:** Preserve the report, mark location unverified, show missing information, and request coordinator follow-up. Never infer coordinates.
2. **Prompt injection in text/image/audio:** Separate system instructions from user content, validate structured outputs, enforce permissions in code, and require human approval for consequential actions.
3. **All suitable rescue boats already assigned:** Keep the incident at life-threat priority, alert the coordinator immediately, show that no suitable resource is available, and do not double-assign or silently queue it.

## 8. Test data and licences

Use synthetic text reports and mock resource inventories. Use team-recorded voice samples and team-owned photographs or public-domain/licensed flood images. Record the source and licence for every non-synthetic image/audio item in the evaluation dataset. Do not use real personal, patient or confidential emergency records.


### Evidence representation update (v0.2.1)

The incident extraction schema represents `people_affected_evidence` as a list of exact excerpts copied from the report. The backend also accepts a legacy scalar string and normalizes it to a one-element list. Every excerpt is checked against the original report text before the people count is retained.


### Explicit people-count parsing update (v0.2.2)

The backend includes a narrow deterministic parser for explicit count expressions in the original source (for example, `family of five` or `20 people`). It can recover a numeric count when the Nexus response supplies the evidence quote but omits the count. Approximate expressions are marked with `people_affected_is_estimate`; conflicting totals remain unknown for coordinator review. No contextual count inference is performed.

### Duplicate workflow implementation update (v0.3.0)

The backend implements deterministic rule-based candidate generation using report-text similarity and, when available, extracted ward/incident-type agreement. Nexus performs a second-stage fuzzy assessment and returns a validated match flag, confidence, reasoning, and exact text evidence. Evidence excerpts are checked against the two original reports. The result is stored as `pending` only when the LLM assessment is positive and meets the configured threshold. Negative assessments are retained as `not_matched_by_ai` for traceability. Neither the rules nor the model can confirm a duplicate.

A coordinator must explicitly choose `confirm_duplicate` or `keep_separate`. Confirmation links both reports to a canonical `incident_groups` record through `incident_group_reports`; all original reports and content remain intact. A previously resolved review cannot be changed through the decision endpoint. The current prototype captures the reviewer name as input; authentication and role-based permissions remain a deployment-hardening requirement.

### Resource coordination implementation update (v0.4.0)

The backend now includes a synthetic resource inventory (`boat`, `water_tanker`, `medical_team`, `food_vehicle`), availability status, dispatch recommendations, explicit coordinator approval, assignment closure and resource release. Resource matching and capacity checks are computed in Python. A confirmed duplicate group is treated as one incident: known people counts are not summed across duplicate source reports. Unnormalised group members do not contribute structured needs/counts, but their original text remains part of the life-threat safety scan.

Nexus is used only to draft explanatory dispatch text, assumptions and risks from validated application-computed candidates. It cannot decide priority, select a resource outside the candidate set, alter availability or dispatch. A P0 incident without a suitable available resource receives a dedicated `resource_shortage` state and `escalation_required` flag. Coordinator approval requires `confirm_dispatch=true`; approval is a separate API operation.

Resource availability is claimed using an atomic conditional update from `available` to `assigned` in the same database transaction as the assignment record. Explicitly insufficient rescue capacity cannot be overridden. Unknown supply quantities or unrecognised capacity units require a documented coordinator capacity check. Assignments can be completed to release their resource.

**Current limitations:** Authentication and role-based permissions are implemented, and audit actors come from the authenticated user. Alembic provides a baseline migration workflow, but existing databases must be backed up and schema-compared before baselining; the initial migration has been verified on SQLite rather than the team's live MySQL database. Nexus modalities still need live checks against the assigned account, and the platform remains a synthetic capstone prototype rather than an operational emergency dispatch service.


### Dispatch explanation format reliability (v0.4.1)

The application requests structured JSON from Nexus for dispatch explanations. Provider JSON mode is preferred where supported; one strict-format retry is allowed after a parse/schema failure. The result must pass Pydantic validation and resource-code allow-list checks. If it remains invalid, the AI draft is marked failed and no AI-generated explanation is claimed. Resource eligibility, shortage state, and approval permissions remain application-code responsibilities.

### Multimodal backend implementation update (v0.5.0)

The backend now has multipart image and audio intake, generated storage keys, media metadata and SHA-256 fingerprints. Image analysis is delegated to a configured Nexus vision model and validated against a strict schema. The vision output records visible hazards and visible-person count separately from total affected people; it must not invent coordinates or verify a location. A visual life-threat possibility may raise an incident to P0, while the model cannot clear a life-threat signal already present in contextual text. Image analysis also populates the shared normalized incident fields for source, location state, people-count state, needs, urgency, life-threat flag and code-calculated priority. Visual location text remains evidence and cannot set a verified ward or coordinates.

Audio reports are transcribed with a separately configured Nexus speech-to-text model. The transcript is stored as untrusted source text and enters the existing text normalisation and priority pipeline. Situation summaries use a code-built database snapshot; when Nexus is unavailable, the application saves the verified facts with an explicit deterministic-fallback status and no AI narrative. Field audio briefings are generated by a separately configured Nexus text-to-speech model. Shift handover records link outgoing/incoming coordinator names, notes and the saved summary, so an advisory text-generation outage does not block recording the handover.

Coordinator-entered location verification writes a separate audit row and sets the location's verified flag; the map feed emits only coordinates with this flag set. No geocoding or coordinates are inferred from ward names. Image, STT and TTS model IDs remain blank until verified against the assigned Nexus key. The implementation does not claim these modalities have been live-tested until the team's own key successfully processes and generates them.


### v0.5.1 audit and retrieval additions

Resource status transitions are recorded as append-only events for manual availability changes, approved dispatches, and assignment completions. Event writes share a transaction with the status change. Coordinator names in the current API are caller-supplied labels only; authentication/role enforcement is still required before deployment. Added list retrieval for situation summaries and shift handovers.

### v0.5.3 situation-summary factuality correction

A live summary comparison showed that the model-generated narrative misstated the number of reports with unknown affected-person counts. Quantitative situation facts are now rendered deterministically from the same database snapshot that is stored with the summary. The model is restricted to qualitative context; output containing digits or common number words is withheld to avoid contradictory numerical claims. Unknown affected-person counts are labelled "unknown/not reported", never as zero. Counts are report-level and are not summed across possible duplicates. Local verification: 79 backend tests pass; the updated output still requires live regression testing against the team's MySQL/Nexus environment.


### Authentication and operational permissions (v0.6.0)
Application API routes require a signed bearer token. Roles are admin, coordinator and viewer. Human approval actions require admin or coordinator. Viewer access is read-only. The first administrator is created locally by a CLI command; there is no public self-signup. Audit actor names for critical operations are derived from the authenticated account rather than free-form request fields.
