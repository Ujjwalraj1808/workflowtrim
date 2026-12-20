# Changelog

## v1.4 development (not released)

v1.4 development by Ujjwal Raj.

The GitHub Actions detector, the savings estimator and all study scripts are unchanged. Published result files are not
regenerated. The repairs differ from the study's version in where some added lines are placed, and they now skip the
unsafe or ineffective cases listed first below.

- Repairs, GitHub Actions: no S2 repair for a `workflow_call` workflow whose group would use `github.workflow` (caller
  and callee could cancel each other); no S3 `cache:` on setup actions too old to have it; no S5 guard on an `if:`
  with several `${{ }}` parts.
- GitLab CI (experimental): a job is not made `interruptible` when a deployment-like job would inherit it.
- Jenkins (experimental): a `timeout` on a step or stage no longer hides a missing pipeline-level timeout.
  Tests: `tests/test_audit_fixes_v14.py`.

- CLI: a local file that is valid YAML but has no `jobs:` section (for example a config file given by mistake) is
  now reported as "not analysed ... not a GitHub Actions workflow" and the command exits with 1, like a file with a
  YAML syntax error. Before, it printed `0 finding(s)`. A repository scan lists such files on stderr. The detector
  (`rules.detect`) is unchanged. Tests: `tests/test_cli_invalid_yaml.py`.
- CI: a `compat` job installs the package with its own dependencies only and runs the tool's tests on Python 3.10,
  3.11 and 3.13 (Ubuntu) and 3.12 (Windows); the main job stays on Python 3.12 with the pinned study packages.
  `pyproject.toml` lists the supported Python versions. On Python 3.10 and 3.11 a minutes total that lies exactly
  on a rounding tie (for example 87 s = 1.45 min) can be shown 0.1 higher, because Python 3.12 changed how `sum()`
  adds floats; the study results were computed on Python 3.12 / 3.13 and `savings.py` is unchanged.
- `CONTRIBUTING.md`, `SECURITY.md` and issue forms (wrong finding or repair, bug, feature request).

- Repairs add only the lines they need in two more cases. In a file without a final newline, S8 puts
  `retention-days` above the last key instead of after it (before, `path: |` became `path: |-` and its last line was
  rewritten; found on `apache/unomi`, `unomi-ci-docs.yml`). A key added to a job, step or `with:` block now stays
  above the blank line that ends the block, and an added top-level `concurrency:` block gets a blank line above it
  as well as below it. Tests: `tests/test_repair_minimal.py`.

- CLI: a local file that is not valid workflow YAML (syntax error, or a top level that is not a mapping) is now
  reported on stderr as "not analysed" and the command exits with 1. Before, it printed `0 finding(s)` and exited
  with 0, which looked like a clean file. Other files given in the same call are still scanned; `--json` output is
  unchanged. A repository scan lists such files on stderr. Tests: `tests/test_cli_invalid_yaml.py`.
- S1 repair per job: the app derives each job's timeout from that job's own successful runs (1.5 x P95, at least
  20 runs, matrix variants pooled) with `savings.job_durations` and `savings.job_timeouts`; a job without enough
  runs gets no timeout. Before, one value per file was written into every job, so a long job in a file of short
  jobs could be cut (24 jobs of 3 min and one of 45 min gave 10 min for all). `repair(timeout=...)` accepts
  `{job: minutes}`; the CLI has `--job-timeout JOB=MINUTES`. The study functions `timeouts_from_runs` and
  `estimate_from_runs` are unchanged (RQ4 `savings.csv` and the hold-out results are byte-identical), so the
  savings estimate in the app still uses one timeout per file. Tests: `tests/test_s1_per_job.py`.
- CI for this repository (`.github/workflows/ci.yml`): pytest, ruff, bandit, pip-audit on `requirements.txt`, and
  WorkflowTrim run on the workflow itself (the job fails on any non-advisory finding). The workflow has none of the
  eight smells: job timeout, cancellation of superseded pull-request runs, pip cache, `paths-ignore` for Markdown
  and `docs/`, shallow checkout, read-only `permissions`. The 6 tests that need the private validation key are
  skipped there.
- Streamlit app: a failure while reading the run history (HTTP error, network error, exhausted rate limit) is now
  a warning; findings and the repairs that need no run history are still shown, and savings show "n/a". Before, it
  raised a traceback. Advisory findings get an `advisory` column and are no longer counted in "Smells found", the
  chart or the savings estimate (a file whose only S2 is an explicit `cancel-in-progress: false` was priced as
  waste). Tests: `tests/test_streamlit_app_v14.py` (they fail on the previous app).
- actionlint: a missing binary, a run longer than 60 s, an exit code other than 0 or 1, or output that is not its
  JSON list now raises `ActionlintError` (a `RuntimeError`). Before, a crash with empty output was read as "no
  error", so the `no_new_actionlint_errors` check could pass without having run. The CLI turns the error into a
  message (exit 1); the app offers no repair whose check could not run. Tests: `tests/test_actionlint_handling.py`.
- Shared workflow helpers in one place (`workflowtrim/wfmodel.py`: `jobs`, `steps`, `run_commands`,
  `GRADLE_CACHE_ACTIONS`); `rules.py` and `repair.py` had their own copies. No behaviour change: on all 9,128 RQ3
  snapshot files the findings, the repaired texts and the applied repairs are identical before and after. The two
  S3 tests (detector `SETUP_INSTALL`, repair `_cache_input`) stay separate on purpose: the repair is stricter.
- Line numbers: `workflowtrim.lines.detect_with_lines` adds the 1-based line of the job key (S1, S3, S7, S8), of
  the `pull_request` (S2) or `schedule` (S5) trigger, or of the trigger in the location (S4, S6). The CLI prints
  `file:line` and its JSON has a `line` field; the app has a `line` column. `detect` is unchanged. On the 9,128
  RQ3 snapshot files every one of the 24,551 findings gets a line. Tests: `tests/test_lines.py`.
- CLI `--dir FOLDER` scans every `*.yml` / `*.yaml` file directly in a folder (no subfolders, as GitHub reads
  `.github/workflows`; `*.repaired.yml` files from `--write` are skipped). `--fail-on finding|any` exits with 3 when
  there are findings (non-advisory, or any), so the CLI can fail a CI job; input errors (1) and failed repair checks
  (2) take precedence. This repository's CI self-check now uses both. Tests: `tests/test_cli_dir_fail_on.py`.
- SARIF 2.1.0 output: `--sarif FILE` (local files and repository scans) via `workflowtrim/sarif.py`. One rule per
  smell; findings are warnings, advisory findings notes; locations are repository-relative paths with the line of
  the job or trigger, so GitHub code scanning shows them on the file. The smell names now live in `sarif.SMELLS`
  (the app reads them from there). Tests: `tests/test_sarif.py`.
- CLI `-v` / `-vv`: progress, and with `-vv` the GitHub API calls (URL, status, remaining rate limit; never the
  token) and the time of the safety checks, on stderr. The retry messages of `fetch.py` ("rate limited, waiting
  ...") are now warnings on stderr; before they were printed on stdout and could break `--json` output.
- CLI: when the reader of the output stops early (`| head`), the command ends with exit 1 and no traceback (on
  Windows a closed pipe shows as OSError EINVAL; only errors of stdout itself are read that way).
- CI: tests run with coverage and fail below 90% line coverage of `workflowtrim` and `app.py` (94% now;
  `pytest-cov` added to the `dev` extra). Tests: `tests/test_cli_pipe_logging.py`.
- CI: a `code-scanning` job writes WorkflowTrim's findings on this repository's workflows as SARIF and uploads
  them to GitHub code scanning (`github/codeql-action/upload-sarif@v4`). Only this job has `security-events:
  write`; it is skipped for pull requests from forks (read-only token).
- CI: `actions/checkout@v7` and `actions/setup-python@v7` (Node.js 24); the v4 / v5 versions ran on the deprecated
  Node.js 20 and GitHub warned on every run.
- Packaging: the package builds as a wheel and sdist that pass `twine check`. One version number
  (`workflowtrim.__version__`, 1.4.0.dev0), `--version`, SPDX licence, classifiers and project links. Dependencies
  are ranges that start at the tested versions (`requirements.txt` still pins exact versions for the study). CI
  builds the wheel, installs it in a clean environment and runs it. Not published to PyPI. Tests:
  `tests/test_packaging.py`.
- Docker: `Dockerfile` (two stages, `python:3.12-slim`, non-root user, only the installed package) and
  `.dockerignore` (only the package files are sent to Docker). A CI job builds the image and runs a scan and a
  repair with its safety checks inside the container. The image is not published to a registry.
- GitHub Action (`action.yml`, composite; installs the tool in its own virtual environment; inputs `path`,
  `fail-on`, `sarif`, passed as environment variables) and pre-commit hook (`.pre-commit-hooks.yaml`, changed
  files under `.github/workflows`). `--file` accepts several files. A CI job runs the action (passing and failing
  case) and the hook. No release tag yet. Tests: `tests/test_action_and_hook.py`.
- Savings: `--savings` in the CLI (with `--days`, `--max-runs`, `--prices`), a per-job breakdown (`by_job`, also in
  the web UI), and a price file for other rates and runner labels. The CLI and the web UI now count S1 minutes only
  for jobs that have S1 (before, the web UI also counted jobs of the same file that already set
  `timeout-minutes`). Without a price file the rates are unchanged. Tests: `tests/test_prices_and_job_savings.py`.
- History: `--history FILE` stores each scan's counts (and savings estimate) in SQLite and prints the change since
  the previous scan of the same repository or folder; `--show-history` lists them. A scan with a file that could
  not be analysed is not stored. Tests: `tests/test_history.py`.
- Tests against recorded GitHub API answers of two of the author's own public repositories (`tests/fixtures/github`,
  only the fields the tool reads), replayed without network or token. `tests/record_github_fixtures.py` records
  them again. Tests: `tests/test_recorded_api.py`.
- Pull request with the repairs: `--pr` previews it (diff, title, text; no writes), `--create-pr` opens it as a
  draft (`--no-draft`). `workflowtrim/pr.py` reads the files at the current commit of the default branch, keeps only
  repairs that pass every safety check, and writes one commit on a new `workflowtrim/fix-...` branch with the Git
  Data API. It never writes to the default branch or merges, opens no second pull request while one of its own is
  open, and deletes its branch if the pull request fails. With `--savings`, S1 is repaired per job. Tests:
  `tests/test_pull_request.py` (fake GitHub).
- Web app: a Trend chart of the smells found by each earlier scan of the same repository (only counts are stored,
  in `workflowtrim_history.db` or `WORKFLOWTRIM_HISTORY`; the public demo keeps none). Tests: `tests/test_app_trend.py`.
- Common adapter engine `workflowtrim/platforms/` (GitHub Actions, GitLab CI, Jenkins); replaces `other_ci.py` and
  `other_repair.py`. `rules.py` and `repair.py` are only wrapped. Tests: `tests/test_platforms.py`.
- Security rules SEC1..SEC4, opt-in with `--security` (`workflowtrim/security.py`). Tests: `tests/test_security.py`.
- Documentation pages in `docs/`, a public-demo entry point in `demo/`. Tests: `tests/test_demo_app.py`.
- Web app: a CI-system choice with a GitLab CI / Jenkins page (paste or upload, findings, repair, download).
- GitLab CI and Jenkins repair (`--repair` / `--write`, `workflowtrim/other_repair.py`): inserts lines only; S1, S2,
  S3 (GitLab) and S8, with deployment-like jobs never made cancellable. Not validated by the systems' own linters.
  Tests: `tests/test_other_repair.py`.
- GitLab CI and Jenkins detection, experimental: `--gitlab FILE`, `--jenkins FILE` (`workflowtrim/other_ci.py`).
  Heuristics translated from the smell catalogue, not evaluated on a labelled data set and not part of the study.
  Tests: `tests/test_other_ci.py`.

## Unreleased (main, 8 Dec 2026): detector rules v0.6, repair v0.12

Not a release. The published v1.0-v1.2 results and their Zenodo archives are unchanged.

### Repair v0.12
- S2: `cancel-in-progress` is only added when the concurrency group contains a per-ref, per-PR or per-run expression
  (`github.ref`, `head_ref`, `ref_name`, `run_id`, `run_number`, `sha`, PR number). A group shared by all runs
  (`group: ci`, `${{ github.workflow }}`) would cancel runs of other branches and deployments.
- S3: a setup-action cache is only added after a checkout of the directory that holds the lock file
  (any checkout for setup-java), and not when the job sets its own cache directory (`npm_config_cache`,
  `YARN_CACHE_FOLDER`, `PNPM_STORE_DIR`, `PIP_CACHE_DIR`, `GOMODCACHE`, `GOCACHE`, `maven.repo.local`, `GRADLE_USER_HOME`).
- S5: a job with its own `if:` keeps it; the guard is combined as `(<old>) && (<guard>)`.
- Files with CRLF line endings keep CRLF; the diff contains only the repair lines.
- Re-run on the 9,128-file snapshot: 24,551 findings (1,169 advisory), 18,002 repairs; all 7,609 files repaired for
  all their smells pass the six automatic checks. The repairs have not been reviewed by people.

### Detector rules v0.5-v0.6 and repair v0.9-v0.11
- S3 is reported only when the job installs or builds something a cache speeds up; S4 not for release, deploy,
  security-scan and housekeeping workflows; S6 ignores tag-only `push`; new `advisory:` finding class.
- S2 no longer overwrites an explicit `cancel-in-progress: false`; S7 detects `fetch-depth: '0'`; S8 keeps artifacts
  needed by approval-gated jobs; repairs are applied one smell at a time when the round-trip editor would change a step.
- Malformed `on:`, `with:` and `jobs:` values no longer raise errors.

### Other
- CLI local-file mode: `python -m workflowtrim --file ci.yml [--repair] [--write] [--json]`.
- Streamlit app shows GitHub API errors instead of a traceback (with a `GITHUB_TOKEN` hint for 401/403).
- `savings.estimate_from_runs`: `by_conclusion`, `S1_success_over`, `timeouts=`, `s1_job_filter=`.
- `pyproject.toml` (package metadata, `workflowtrim` command); tests moved to `tests/` (207 tests);
  analysis scripts in `experiments_v05/`.
