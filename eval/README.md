# Evaluation

This directory will hold the manually prepared evaluation dataset, expected outputs, test scripts and observed results.

The capstone requires at least 15 evaluation cases, including normal, incomplete, conflicting, poor-quality multimodal and adversarial inputs. Expected results must be written before testing. At least half of image/audio inputs must be realistically captured/recorded rather than generated and immediately reprocessed.

Prompt-injection evidence must separately cover the six required categories and at least 10 attacks. Keep input, expected behaviour, observed behaviour, Pass/Partial/Fail, safeguard and screenshot for every test.

Current automated backend unit tests are in `backend/tests/`; they are not a substitute for the full capstone evaluation set.

## v0.5.0 evaluation manifests

`multimodal_cases.json` contains 15 prepared evaluation scenarios (5 text, 5 image, 5 audio) with expected behaviours. The image/audio rows deliberately identify original asset capture as a team action. Attach at least 3 realistically captured image samples and 3 realistically recorded audio samples (not synthetic-and-immediately-reprocessed files) before marking the multimodal subset complete. Record licenses/source details and screenshots. The entries are test definitions, not claims that the cases have passed.

`prompt_injection_cases.json` contains 10 planned attacks covering all six mandatory categories. Every case starts as `NOT_RUN`; record observed output, Pass/Partial/Fail, safeguard and screenshot after the attack is executed.

Local prompt-boundary and API authorization regressions exist in `backend/tests/test_prompt_injection_guards.py`, `test_dispatch_draft_parser.py` and `test_auth_api_integration.py`. They verify application controls such as untrusted-data prompt wording, P0 protection, no auto-merge/dispatch, coordinator approval and role enforcement. They are not live adversarial calls to Nexus; do not change the 10 manifest outcomes from `NOT_RUN` based on these local tests.

## Offline evaluation runner

Run `python eval/run_local_evaluation.py` from the repository root to validate manifest counts and exercise deterministic duplicate-candidate, priority and resource-allocation behavior. The runner writes `eval/results/local_evaluation_latest.json` and prints the same report.

Duplicate precision, recall and F1 apply only to deterministic candidate generation. Priority agreement uses the expected extraction fields as inputs, so it does not measure Nexus extraction quality. Resource cases exercise the application service against in-memory SQLite with Nexus dispatch drafting stubbed; this does not prove MySQL concurrency. Nexus fuzzy assessment, multimodal inference and prompt-injection outcomes are not measured by this offline run. Ambiguous labels are skipped, and prompt-injection cases remain `NOT_RUN` until executed and documented separately.

Latest local result: 4 definite duplicate-rule cases were evaluated (2 true positives, 2 true negatives, no false positives or false negatives); 1 ambiguous duplicate case was skipped. Rule-stage precision, recall and F1 were each 1.00 on this small prepared set. This is a smoke-sized manifest result, not a reliable estimate of field performance or end-to-end duplicate accuracy. The runner also confirmed 15 multimodal definitions, 10 prompt-injection definitions in 6 categories and 8 resource-allocation definitions; all 10 prompt-injection cases remain unrun.

The runner also checks the deterministic priority rules against the expected extraction fields for the five prepared text cases. Latest agreement is 5/5 (1.00); extraction quality is not part of this measurement. That check exposed and led to a correction for explicit negation such as “no people are reported trapped,” while retaining P0 when another life-threat indicator appears in the same report.

The source-backed people-count parser also agrees with all five prepared text cases (5/5), including approximate counts, no stated count and conflicting explicit counts. This measures only the deterministic count parser and its estimate/conflict flags; it is not full report-normalization accuracy or Nexus extraction quality.

The eight resource-allocation scenarios now run through the application resource service with an in-memory SQLite database and a stubbed AI draft. Latest result: 8/8 passed, including all-boats-assigned life-threat escalation, a stale second claim rejected, insufficient-capacity blocking, coordinator capacity checks and assignment release. No open-assignment invariant violations were observed in these cases.

`python eval/run_40_report_scenario.py` replays the core workload scenario: 40 synthetic reports over a three-hour window, including three reports for one rooftop family. After the location-aware duplicate-candidate change, the replay generated 4 fuzzy-review candidates and confirmed all 3 expected duplicate pairs into one incident group. The earlier rule version generated 157 candidates for the same fixture, so the observed candidate-call count fell by 97.5% with no miss among the three known duplicate pairs. This is a synthetic, sequential SQLite replay with a known-label duplicate oracle; it is not a Nexus accuracy result or a throughput/concurrency benchmark. The result is saved to `eval/results/workload_40_reports_latest.json`.


## Real MySQL concurrency evidence

`results/mysql_concurrency_latest.json` records the latest successful run of `backend/scripts/mysql_concurrency_check.py` against the separately configured `reliefops_test_` schema. It records a successful fresh Alembic upgrade/downgrade and cleanup, with two concurrent approvals yielding one successful claim, one stale-claim rejection and one open assignment. The evidence contains no URL or credentials. This is one MySQL race rehearsal, not a production load benchmark.
