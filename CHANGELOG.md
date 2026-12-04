# Changelog

## Unreleased: v1.3 development (branch `improvement/v1.3-detector-repair-validation`), 4 Dec 2026

Detector rules v0.4 to v0.5, repair v0.9 to v0.10, savings estimator extended. Published v1.0 results are unchanged.

### Fixed
- S2 repair no longer overwrites an explicit `cancel-in-progress: false` (it was still present in v1.1 and v1.2) and is skipped when a comment mentions concurrency or cancelled runs.
- S8 repair no longer shortens an artifact that an approval-gated (`environment`) downstream job needs.
- `check()` no longer reports a deliberately kept long `retention-days` as a remaining smell (four false failures in the v0.9 re-run).
- The round-trip editor can no longer change a step or command unnoticed: repairs are applied one smell at a time when it would (the `firecrawl/firecrawl` `eval-prod.yml` case).

### Changed (detector)
- S3: reported only when the job installs or builds something a cache speeds up; `setup-go` v4+ and SHA pins, explicit `cache` input, `package-manager-cache: false` and Gradle actions that cache are not reported.
- S4: not reported for release, deploy, security-scan and housekeeping workflows or tag-only `push`; advisory when the purpose is unclear.
- S6: tag-only `push` is not a duplicate trigger.
- New advisory finding class (`advisory:` prefix).
- Effect on the 9,128-file snapshot: 28,668 findings (v0.4) become 24,533 (1,152 advisory); 18,830 repairs (v0.8) become 17,908 (v0.10).

### Added
- `savings.estimate_from_runs`: `by_conclusion`, `S1_success_over`, `timeouts=`, `s1_job_filter=`.
- `experiments_v05/` (RQ1 sensitivity, RQ2 diagnostic, RQ3 comparison, RQ4 split and hold-out, validation-package builders and analysis scripts, agreement statistics).
- Tests: `test_rules_v05.py`, `test_repair_v010.py`, `test_agreement.py` (suite: 86 to 124 cases).

### Not done (needs people)
- Independent labelling, 60-repair review of v0.10, fresh S3/S4 sample labelling, maintainer study, Turnitin/iThenticate check. See HUMAN_ACTION_REQUIRED.md.
