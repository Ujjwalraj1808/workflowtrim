# WorkflowTrim

**Finds and fixes wasted CI compute.** Checked repairs for GitHub Actions (GitLab CI and Jenkins are experimental), security rules, SARIF output for code scanning, and draft pull requests with the fixes.

[Live demo (no install)](https://workflowtrim.streamlit.app) · [Documentation](https://ujjwalraj1808.github.io/workflowtrim/) · [Zenodo DOI](https://doi.org/10.5281/zenodo.23417009)

A tool that detects resource-waste smells in GitHub Actions workflows, repairs six of them with minimal checked edits, and estimates the CI minutes saved from a repository's own run history.

WorkflowTrim downloads the `.github/workflows/*.yml` files of a GitHub repository and checks them against a catalogue of eight resource-waste smells: configuration patterns that are valid and functional but cause compute minutes to be consumed without contributing to the workflow's purpose.

**Status:** current code: detector rules v0.6 and repair v0.12 (December 2026; not a tagged release and not archived on Zenodo, see *Repair v0.12* below). Latest release: v1.2 (21 Oct 2026; detector rules v0.4, repair v0.9), archived on Zenodo. Release v1.0 (repair v0.8) produced the results of the first paper version; those numbers are unchanged and kept in `rq2/`, `rq3/` and `rq4/`. Contents: detector, dataset of 1,000 searched / 817 included repositories, RQ2 detector evaluation, automated repair with six automatic checks per repaired file, savings estimation from run history (S1 and S2), a command line with a local-file mode, and a Streamlit web UI.

## Smell catalogue

| ID | Smell | Why it wastes resources | Repair |
|----|-------|-------------------------|--------|
| S1 | Missing job timeout | A hung job runs for up to 360 minutes (GitHub default) | add `timeout-minutes` = max(10, 1.5 × P95 of the file's successful job durations); needs 20+ successful jobs in the run history, otherwise detect-only |
| S2 | No PR run cancellation | Superseded pull-request runs keep executing after newer commits are pushed | add `concurrency` with group `${{ github.workflow }}-${{ github.event_name == 'pull_request' && github.ref \|\| github.run_id }}` and `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`: each PR shares one group, every other run gets its own, so push runs (deploys, releases) are neither cancelled nor queued behind each other |
| S3 | Missing dependency cache | Dependencies are downloaded and installed from scratch on every run | add the `cache:` input that matches the job's install command: `npm ci` → npm, yarn with `--frozen-lockfile`/`--immutable` → yarn, `pnpm install` after `pnpm/action-setup` → pnpm, `pip install -r <file>` → pip + `cache-dependency-path`, `mvn`/`mvnw` → maven, `gradle`/`gradlew` → gradle, `go build/test/…` → true. Skipped when the command does not imply the lock file (setup-node fails without it) or `cache:` is set explicitly |
| S4 | No path filtering | Full pipeline runs even for documentation-only changes | detect only: a workflow skipped by `paths-ignore` leaves required checks "Pending" and blocks merging |
| S5 | Unguarded scheduled run on forks | Scheduled jobs run on forks that enable scheduled workflows (disabled by default on forks; the minutes are the fork's) | add `if: github.event_name != 'schedule' \|\| github.repository == 'owner/repo'` to jobs without an `if` (push / pull_request runs in forks keep running) |
| S6 | Duplicate triggers | `push` and `pull_request` both fire for the same commit | restrict `push` to the default branch; skipped when `push` already has `branches-ignore`, `tags` or `tags-ignore` (adding `branches` would be invalid or would start runs on every default-branch push) |
| S7 | Unnecessary full clone | `fetch-depth: 0` downloads the entire git history | detect only (manual review) |
| S8 | Over-long artifact retention (storage) | Artifacts are stored for 90 days by default; this wastes storage, not compute minutes | set `retention-days: 7` |

## Installation

To use only the command line tool, install it from GitHub (not on PyPI yet):

```
pip install "git+https://github.com/Ujjwalraj1808/workflowtrim.git@dev/v1.4-fixes"
workflowtrim --version
```

Or run it in Docker, from a clone of this repository:

```
docker build -t workflowtrim .
docker run --rm -v "${PWD}:/work" workflowtrim --dir .github/workflows
```

The folder mounted on `/work` is the one that is read; `--write` and `--sarif` write there. The container runs as an ordinary user (uid 10001), so on Linux add `--user "$(id -u):$(id -g)"` when it has to write files.

In another repository, as a GitHub Action (the step fails on findings that are not advisory):

```yaml
      - uses: actions/checkout@v7
      - uses: Ujjwalraj1808/workflowtrim@<commit-sha>
        with:
          path: .github/workflows   # default
          fail-on: finding          # default; "any" or "" (never fail)
          sarif: ""                 # a file name, to upload with github/codeql-action/upload-sarif
```

As a [pre-commit](https://pre-commit.com) hook, which checks changed workflow files before each commit (`.pre-commit-config.yaml`):

```yaml
repos:
  - repo: https://github.com/Ujjwalraj1808/workflowtrim
    rev: <commit-sha>
    hooks:
      - id: workflowtrim
```

No release tag contains the action or the hook yet, so give a commit.

For the web UI, the tests and the study scripts, use a clone. Requires Python 3.10+ (developed and verified on Python 3.12.10, Windows). From the project root:

```
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell: .\.venv\Scripts\Activate.ps1   |   macOS / Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps   # optional: installs the `workflowtrim` command (see pyproject.toml)
```

`requirements.txt` pins the versions the tests and the study scripts were run with; `actionlint-py` provides the `actionlint` binary used by the repair safety checks (it is found in the environment's `Scripts`/`bin` folder even when the environment is not activated). If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` in that window first, or call `.venv\Scripts\python.exe` directly.

A GitHub personal access token is recommended for repository scans (unauthenticated requests are limited to 60 per hour; local-file scans need no token and no network). Create one at https://github.com/settings/tokens with no scopes selected, then set it as an environment variable:

```
# Windows CMD
set GITHUB_TOKEN=ghp_xxxxx

# Windows PowerShell
$env:GITHUB_TOKEN="ghp_xxxxx"

# macOS / Linux
export GITHUB_TOKEN=ghp_xxxxx
```

## Usage

Analyse a single repository (detect only):

```
python -m workflowtrim owner/repo
python -m workflowtrim owner/repo --json
```

Scan local workflow files and preview the repair (v1.3 final; no network, the original file is never changed):

```
python -m workflowtrim --file ci.yml                                   # findings only
python -m workflowtrim --file ci.yml --repair --target-repo owner/name --branch main --timeout 15
python -m workflowtrim --file ci.yml --write --target-repo owner/name --branch main --timeout 15   # saves ci.repaired.yml next to ci.yml
python -m workflowtrim --file ci.yml --json
python -m workflowtrim --dir .github/workflows                          # every *.yml / *.yaml in the folder
python -m workflowtrim --dir .github/workflows --fail-on finding        # exit 3 on findings: fails a CI job
python -m workflowtrim --dir .github/workflows --sarif workflowtrim.sarif   # also write SARIF 2.1.0
python -m workflowtrim --dir .github/workflows -v                       # progress on stderr; -vv adds API calls and timings
```

`--target-repo` enables the S5 repair, `--branch` the S6 repair and `--timeout` (minutes, from your own run history) the S1 repair; without them those three repairs are not made. `--fail-on finding` (findings that are not advisory) or `--fail-on any` (advisory ones too) makes findings fail the command; without it they do not change the exit code. Exit codes: 0 success, 1 usage or input error, 2 a repair failed one of its safety checks (it is then not saved), 3 findings with `--fail-on`. When the reader of the output stops early (`| head`, `| more`), the command ends quietly with exit 1.

`--sarif FILE` also writes the findings as SARIF 2.1.0, the format of GitHub code scanning: each finding then appears in the repository's Security tab and on the pull-request diff, at the line of the job or trigger. Run the command from the repository root so the paths match. A job that uploads it (`security-events: write` is needed for the upload):

```yaml
      - run: python -m workflowtrim --dir .github/workflows --sarif workflowtrim.sarif
      - uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: workflowtrim.sarif
          category: workflowtrim
```

Apply a repair by committing the `.repaired.yml` content on a new branch and opening a pull request; roll back by deleting the branch or the `.repaired.yml` file.

Example output (illustrative; the findings of a live repository change as its workflows change):

```
pallets/flask: 5 workflow file(s), 17 finding(s)

S1  tests.yaml                   tests                no timeout-minutes (default 360 min)
S3  tests.yaml                   tests                actions/setup-python without cache input
S4  pre-commit.yaml              on.push              no paths / paths-ignore filter
```

## Pull request with the repairs

WorkflowTrim can open the repairs as a pull request in a repository you can push to:

```
python -m workflowtrim owner/repo --pr                       # preview: the diff, title and text; nothing is written
python -m workflowtrim owner/repo --create-pr                # opens it as a draft pull request
python -m workflowtrim owner/repo --savings --create-pr      # S1 too, with timeouts from each job's run history
```

The files are read at the current commit of the default branch; only files whose repair passes every safety check are included, as one commit on a new branch `workflowtrim/fix-<date>-<time>`. The pull request is a draft (`--no-draft` for a normal one). WorkflowTrim never writes to the default branch and never merges; it opens no second pull request while one of its branches has an open one, and deletes its branch again if the pull request cannot be opened.

The token in `GITHUB_TOKEN` must be allowed to change workflow files: a fine-grained token with Contents, Pull requests and Workflows set to Read and write for that repository, or a classic token with the `repo` and `workflow` scopes. The `GITHUB_TOKEN` of a GitHub Actions run cannot change workflow files, so this runs from your own machine.

## GitLab CI and Jenkins (experimental)

```
python -m workflowtrim --gitlab .gitlab-ci.yml
python -m workflowtrim --jenkins Jenkinsfile
```

The same kinds of waste, translated to each system. These checks have **not been evaluated on a labelled data set** and are not part of the WorkflowTrim study, which covers GitHub Actions only. `--json`, `--sarif`, `--fail-on` and `--history` work with them.

| Smell | GitLab CI | Jenkins |
|---|---|---|
| S1 | job has no `timeout` | no `timeout` in the Jenkinsfile |
| S2 | no job is `interruptible: true` | superseded builds are not aborted |
| S3 | installs dependencies without `cache` | not checked |
| S4 | no `rules: changes` (advisory) | not checked |
| S6 | branch and merge-request pipelines for one commit | not checked |
| S7 | `GIT_DEPTH: 0` | `shallow: false` |
| S8 | artifacts without `expire_in` | artifacts archived without `buildDiscarder` |

### Repair

```
python -m workflowtrim --gitlab .gitlab-ci.yml --repair --timeout 30
python -m workflowtrim --jenkins Jenkinsfile --write --timeout 30
```

`--repair` previews the diff; `--write` saves `.gitlab-ci.repaired.yml` / `Jenkinsfile.repaired` and leaves the original unchanged. Lines are only inserted, so comments and formatting stay. Take `--timeout` (or, for GitLab, `--job-timeout JOB=MINUTES`) from your own run history.

| Fix | GitLab CI | Jenkins (declarative only) |
|---|---|---|
| S1 | `timeout:` per job | `timeout(...)` option |
| S2 | `interruptible: true`, never on deployment-like jobs | `disableConcurrentBuilds(abortPrevious: true)`, not if the file deploys or waits for input |
| S3 | `cache:` for npm, pip and Gradle jobs | none |
| S8 | `expire_in: 1 week` | `buildDiscarder` that trims old artifacts only |

S4, S6 and S7 are left to you, with the reason printed, because a fix could stop jobs from running or break a build. There is no offline linter for either system, so validate a repaired file with GitLab's CI Lint or the Jenkins declarative linter before using it.

In the web app (`streamlit run app.py`), choose **GitLab CI** or **Jenkins**, then paste or upload the file to see the findings, the diff and a download of the repaired file.

Files pulled in with GitLab `include:` cannot be seen, so findings that they could settle are advisory. Jenkins files are read as text (comments and strings ignored), so shared libraries are not followed.

## Security rules

`--security` (or the checkbox in the web app) also reports unpinned actions (SEC1), unsafe `pull_request_target` (SEC2), broad token permissions (SEC3) and untrusted text expanded inside scripts (SEC4) in GitHub Actions workflows. Report only; not part of the study. Details: [docs/security.md](https://github.com/Ujjwalraj1808/workflowtrim/blob/dev/v1.4-fixes/docs/security.md).

## Web UI

```
streamlit run app.py
```

Enter a repository, click **Analyze**: summary metrics, a smell distribution chart, the findings table, per-file repairs shown as a unified diff with four safety checks (repaired YAML parses, the reported smells are gone, jobs and steps are unchanged, no actionlint error that the original did not already have), and the estimated waste from the repository's run history (see below). Each fixed file can be downloaded.

## Savings estimation

`workflowtrim/savings.py` estimates the compute minutes and cost that the detected smells caused, from the repository's real GitHub Actions run history:

- **Data:** the most recent 300 completed runs from the last 90 days (`GET /actions/runs`), and the jobs of each run (`GET /actions/runs/{id}/jobs`). Job-level `started_at` / `completed_at` are used because the run-level `updated_at` is not a completion time (it changes, for example, when a pull request is closed).
- **S2:** for consecutive `pull_request` runs of the same workflow file on the same branch, the job-minutes of the earlier run that were still executing after the next run started, i.e. what the S2 repair would have stopped.
- **S1:** per workflow file, timeout = max(10, ceil(1.5 × P95 of successful job durations)), from at least 20 successful jobs (the same value the S1 repair writes). For failed, cancelled or timed-out jobs longer than it, the minutes beyond it. The multiplier is a parameter (`estimate_from_runs(..., multiplier=...)`) for sensitivity analysis.
- Only workflow files in which the smell was detected are counted.
- **Cost:** minutes × GitHub-hosted runner rate by OS, taken from the job labels (Linux $0.006, Windows $0.010, macOS $0.062 per minute; GitHub list price for standard hosted runners since 1 Jan 2026).
- S3, S4 and S5 are not estimated: they need data the run history does not provide (per-run changed files, fork runs, install-step timings).

**From the command line** (set `GITHUB_TOKEN`; one API call per run):

```
python -m workflowtrim owner/repo --savings                                  # last 90 days, up to 300 runs
python -m workflowtrim owner/repo --savings --days 30 --max-runs 100 --json
python -m workflowtrim owner/repo --savings --prices prices.json
```

The estimate is also listed **per job** (in the CLI and the web UI). Only jobs that have the smell are counted: a job that already sets `timeout-minutes` adds no S1 minutes.

**Prices.** A JSON file of runner label: USD per minute replaces or extends the list prices, for example for larger or self-hosted runners:

```json
{"linux": 0.006, "ubuntu-latest-8-cores": 0.022, "self-hosted": 0}
```

`linux`, `windows` and `macos` replace the price of that OS; any other key is matched against the job's runner labels, and `self-hosted` wins over other labels. Without a file every job is priced by its OS.

**History.** `--history FILE` stores the counts of each scan (and the savings estimate) in a local SQLite file and says what changed since the previous scan of the same repository or folder; `--show-history` lists the stored scans:

```
python -m workflowtrim --dir .github/workflows --history workflowtrim.db
python -m workflowtrim --dir .github/workflows --history workflowtrim.db --show-history
python -m workflowtrim owner/repo --savings --history workflowtrim.db
```

Only counts are stored, no workflow text and no token.

Jobs are fetched with 8 parallel requests. In the web UI, results are cached on disk per repository per day, so analysing the same repository again on the same day is instant, also after a Streamlit restart (clear with **⋮ → Clear cache**).

## Building a dataset

Two strata per language, 100 searched repositories each (5 languages x 2 strata = 1,000 searched):

```
python collect.py 100 Python popular          # stars >= 100, most-starred first
python collect.py 100 Python less-popular     # stars 100..1000, most recently updated first
# ... repeat both lines for JavaScript, TypeScript, Go, Java
python summarize.py                           # dataset construction, summary, prevalence tables
```

All repositories were pushed in 2026 and are neither archived nor forks. `collect.py` writes `repos.csv` (every searched repository, with an `excluded` reason if it is left out) and `findings.csv` (one row per finding). Exclusion reasons: `no_build_manifest` (no build/package manifest for the language in the repository root, e.g. curated lists and documentation-only repositories) and `no_workflows`. `summarize.py` analyses only included repositories and reports the exclusions. The script can be re-run safely (repositories already in `repos.csv` are skipped) and waits for the API rate-limit reset instead of stopping; the full 1,000 takes a few hours.

## RQ2: detector accuracy

```
python rq2_sample.py     # once: draws the fixed sample (seed 2026) and writes rq2/annotator_A.xlsx, rq2/annotator_B.xlsx
python rq2_score.py      # after labelling: kappa + agreement, disagreements, then precision / recall / F1
```

The sample has 100 random workflow files (sheet `recall`, every smell labelled Y/N without seeing the detector output) and 50 detector findings per smell (sheet `precision`, labelled TP/FP). Sampled files are saved in `rq2/files/` so labels refer to a fixed snapshot. Two annotators label independently following [ANNOTATION.md](https://github.com/Ujjwalraj1808/workflowtrim/blob/main/ANNOTATION.md); disagreements are resolved in `rq2/resolved.csv`.

## RQ3: repair correctness

```
python rq3_snapshot.py               # once: snapshot of every included repository's workflow files (needs git)
python rq3_repair.py                 # repairs every file, runs the safety checks, writes the RQ3 tables
python rq3_repair.py --minutes 9     # same, stopping after 9 minutes; run again to continue
```

`rq3_snapshot.py` makes a sparse, shallow clone of each included repository and copies `.github/workflows/*.yml|yaml` to `rq3/files/`; `rq3/snapshot.csv` records the commit SHA and date of each snapshot. `rq3_repair.py` repairs each smell in isolation and all smells together (S1 with a fixed 30-minute timeout, since no run history is used here; S4 and S7 are detect-only), and checks that the result parses, the repaired smell is gone, jobs and steps are unchanged, actionlint reports no new error, a second repair changes nothing and no new smell appears. Progress is saved in `rq3/progress.jsonl`, so the run can be stopped and continued.

Outputs: `rq3/findings.csv` (every finding: repaired, skipped with reason, or detect-only), `rq3/repairs.csv` (checks and diff size per file and scope) and `rq3/review.xlsx` (a fixed random sample of 20 diffs per repairable smell for manual review, see [rq3/REVIEW.md](https://github.com/Ujjwalraj1808/workflowtrim/blob/main/rq3/REVIEW.md); `rq3/pilot_sample.csv` lists the discarded pilot sample, which is excluded).

Manual review: two reviewers labelled the 120 diffs independently (`rq3/review_A.xlsx`, `rq3/review_B.xlsx`) and resolved the 21 disagreements together (`rq3/disagreements.xlsx`). `python rq3_review_score.py` prints agreement, Cohen's kappa and the final verdict per smell and writes `rq3/review_resolved.csv`: 100 of 120 repairs correct (83.3%, 95% Wilson CI 75.7–88.9%), 11 incorrect, 9 unsure; raw agreement 82.5%, kappa 0.33.

## RQ4: savings in real run history

```
python rq4_savings.py            # selects repositories, downloads their run history (needs GITHUB_TOKEN), prints the tables
python rq4_savings.py report     # tables only, from the downloaded data
```

Repositories of the RQ3 snapshot with an S1 or S2 finding are shuffled per stratum (seed 2026) and checked in that order; the first 10 per stratum with at least 100 completed runs in the 90 days before the snapshot date are used, whatever their savings; a repository whose run history cannot be downloaded (deleted, made private) is recorded in `rq4/raw/*.error.txt` and replaced by the next candidate. For each, the newest 500 completed runs in that window and their jobs are saved in `rq4/raw/`, with the date of the last commit that changed each smelly workflow file. The detector is then run on every version of each smelly file committed in the window: the file's runs are used from the date since which its S1 jobs and S2 have been as in the snapshot without interruption (filter `smells_unchanged`; a commit that does not change them, such as an action version bump, does not cut the history). The stricter filter `file_unchanged` (only runs after the file's last change) is reported for comparison. S1 counts only the jobs that have the smell, and minutes that both repairs would save are counted once in the total. The S1 timeout multiplier is varied (1.25, 1.5, 2.0). Outputs: `rq4/candidates.csv` (every repository checked, with its run count) and `rq4/savings.csv` (per repository, filter and multiplier: runs, days covered, job-minutes, S1 and S2 waste, waste as % of job-minutes, minutes and list-price cost per 30 days). Costs are GitHub-hosted list prices; public repositories do not pay for these minutes, and self-hosted runners are priced like GitHub-hosted ones. The script waits for the API rate limit and can be stopped and run again.

## Statistics

```
python stats.py
```

Prints 95% intervals for the prevalence of each smell (Wilson for repository shares; for file shares a bootstrap that resamples repositories, 2,000 resamples, seed 2026), the popular vs less-popular comparison (Fisher's exact test on repositories, Mann-Whitney U on each repository's share of files with the smell, Holm-corrected over the eight smells), Wilson intervals for RQ2 precision and recall, and the precision-adjusted file share of each smell (file share x precision, with both resampled).

## Journal version: baseline, extra analyses, fork study

```
python rq2_baseline.py reimpl    # four checks of Khatami et al.'s gha-ci-detector 0.0.3, transcribed
python rq2_baseline.py score     # file-level P/R/F1 of both detectors on the 100 RQ2 recall files
python jss_extra.py              # RQ1 co-occurrence; RQ4 per-repository shares and bootstrap interval
```

`rq2_baseline.py run` runs the original detector instead (install `gha_ci_detector-0.0.3-py3-none-any.whl` from its replication package, doi:10.5281/zenodo.12207164, with the pinned `yamllint==1.35.1 ruamel.yaml==0.18.6`); `score-original` scores its output.

`pr_study.py` prepares the developer study: for the RQ3 repairs that both reviewers judged correct, it checks on the live repository that the file is unchanged and the project is active, regenerates the repair with the current tool (S1 timeout from the run history), and writes one folder per candidate under `pr/` with the repaired file, the diff and the pull-request text; nothing is sent by the script. `pr/tracking.csv` records what happens to each pull request, and `python rq5_score.py` reports acceptance and response rates per smell. The `pr/` folder is not committed.

`fork_study.py` measures the job minutes saved by the S3 (cache) repair in real runs: it forks repositories into your account, adds the original and the repaired workflow as `wt-base.yml` and `wt-fix.yml` (manual trigger only), runs them alternately and compares their job minutes. Steps: `plan`, `setup`, `run`, `report`; it needs a classic `GITHUB_TOKEN` with the `repo` and `workflow` scopes. Delete the forks yourself afterwards.

## Running the tests

`tests/test_recorded_api.py` runs the tool against answers recorded from the real GitHub API (no network, no token). To record them again: `python tests/record_github_fixtures.py owner/name tests/fixtures/github/<name>.json`, then update the expected values in the test.

```
python -m pytest -q
python -m pytest -q --cov=workflowtrim --cov=app --cov-report=term-missing --cov-fail-under=90   # as in CI (needs pytest-cov)
```

The suite lives in `tests/` (`pyproject.toml` sets `testpaths`, `pythonpath` and disables the pytest cache). Test counts are the number of pytest test cases collected and passed (parametrised tests count once per case). Tagged releases: 65 (v1.0), 73 (v1.1), 82 (v1.2); development branch: 124 (4 Dec 2026), 152 (6 Dec 2026); v1.3 final: 187; repair v0.12: 207. All pass on Python 3.12.10; `actionlint` must be installed (`requirements.txt`). Run all study scripts from the project root; they open `repos.csv`, `rq2/`, `rq3/` and `rq4/` by relative path. `rq3_repair.py` and the other study scripts overwrite the historical result files, so reproduce them only in a scratch copy: copy `workflowtrim`, `experiments_v05`, `rq2`, `rq3`, `rq4`, `stats.py`, `summarize.py`, `rq2_score.py`, `rq3_repair.py`, `rq4_savings.py`, `findings.csv`, `repos.csv`, `review.csv` and `requirements.txt`, set `PYTHONPATH` to the scratch folder and compare the outputs with `Get-FileHash` (see `docs/verification_logs/rq_reproduction_2026-12-07.md`).

Static checks: `python -m ruff check workflowtrim app.py tests` (configuration in `pyproject.toml`) and `python -m bandit -q -r workflowtrim app.py`. Dependency audit: `python -m pip_audit -r requirements.txt`.

Audit scripts of this copy (`final_audit/scripts/`, run from the root; results in `final_audit/logs/`): `validate_results.py` (recomputes every reported metric), `check_consistency.py` (manuscripts/reports/README against each other), `verify_report_toc.py` and `check_docx_pdf_consistency.py` (reports), `verify_references.py` (online check of every bibliography entry), `check_project_integrity.py` (dependencies, datasets, paths), `check_streamlit.py` (UI with a simulated API), `compare_rq3_rerun.py` (RQ3 re-run against the published results), `build_reports.py` (rebuilds the report DOCX/PDF; needs Microsoft Word). Some of them contain paths of the earlier folder layout (see `docs/moves_log.csv`).

## Project structure

Folders marked `*` are kept only in the authors' local copy (private validation data, manuscripts, reports, PDFs) and are not part of the public repository.

```
workflowtrim/
  __main__.py   command-line entry point
  fetch.py      downloads workflow files via the GitHub REST API
  rules.py      one detection function per smell (S1-S8)
  repair.py     one repair function per repairable smell; ruamel.yaml round-trip keeps comments and formatting
  savings.py    waste estimation (S1, S2) from run history
app.py          Streamlit web UI (analyze + repair + savings)
collect.py      dataset collection (strata, exclusion criteria)
review.csv      manual review of the automatic exclusions (repo, excluded, note)
rq2_sample.py   RQ2 sample and labelling workbooks
rq2_score.py    RQ2 agreement and precision / recall / F1
ANNOTATION.md   RQ2 annotation protocol
rq3_snapshot.py RQ3 snapshot of the dataset's workflow files
rq3_repair.py   RQ3 repair coverage, safety checks and review sample
rq3_review_score.py RQ3 manual review: agreement and verdict per smell
stats.py        confidence intervals, strata tests, precision-adjusted prevalence
rq4_savings.py  RQ4 repository selection, run-history download, savings tables
summarize.py    prevalence tables from the CSVs
rq2_baseline.py comparison with the detector of Khatami et al. (RQ2)
jss_extra.py    co-occurrence (RQ1) and savings uncertainty (RQ4)
fork_study.py   fork experiment: real minutes saved by the S3 repair
pr_study.py     developer study: prepares repair pull requests from reviewed repairs (nothing is sent)
rq5_score.py    developer study: acceptance and response rates from pr/tracking.csv
paper/figures/  scripts that draw the paper's figures and the graphical abstract
tests/          pytest suite (detector, repair, CLI, UI, savings, study scripts, statistics)
experiments_v05/ v1.3 experiments (RQ1 sensitivity, RQ2 diagnostic, RQ3/RQ4 re-analysis) and validation analysis scripts
validation/*    human-validation evidence: completed rater sheets, adjudication, 60-repair reviews, results/, unresolved_items_investigation/
audit_evidence/* Phase 1 findings register and SHA-256 manifest of the validation files
rq2/ rq3/ rq4/ + findings.csv repos.csv review.csv   historical v1.0 data and results (never overwrite)
manuscripts/*   manuscript sources
final_audit/* PROJECT_MEMORY/* reports/* report_final/* report_tools/* guide_tools/   audit logs, memory notes, report builders
docs/*          status documents, guides and reports, archive of superseded documents, moves_log.csv, FILES_MOVED_REMOVED.md
archive/*       byte-identical duplicates moved out of the way (nothing was deleted)
reference_docs/* research author pdf/*   background material and the cited papers (PDFs)
```

## Changes after v1.0

**Repair v0.9 (release v1.1), not used for the paper's results.** Fixes for the incorrect repairs found in the RQ3 manual review: S3 points `cache-dependency-path` at the lock / requirements file in the directory the install runs in (`working-directory`, `defaults.run.working-directory`, or an earlier `cd dir`), and is skipped when that directory is an expression or a shell variable, when a Gradle action (`gradle/actions/setup-gradle`, `gradle/gradle-build-action`) already caches, and when setup-node has `package-manager-cache: false`; S8 keeps a `retention-days` value that the developers set explicitly and only adds one when it is missing. The detector rules are unchanged (v0.4).

## Version 1.3 development (detector v0.6, repair v0.11)

Not released and not archived on Zenodo. Everything below is on the development branch; the numbers of the first paper version (v1.0) are unchanged and kept in `rq2/`, `rq3/`, `rq4/`. The v0.5/v0.10 numbers of 4 Dec 2026 are kept in `experiments_v05/results/rq3_v05/`; the patched run (6 Dec 2026) is in `experiments_v05/results/rq3_v06/`.

**Patch of 6 Dec 2026 (v0.6 / v0.11):** the S2 repair no longer adds a workflow-level `cancel-in-progress` over an explicit job-level `cancel-in-progress: false` (14 repairs of the v0.10 run in the snapshot), a job-level `false` is an advisory S2 finding, S7 also reads `fetch-depth: '0'` written as a string, and a `with:` that is not a mapping or a list-valued `jobs:` no longer makes the detector, the repair or `check()` raise an error. Tests: `test_s2_safety.py`, `test_robustness_v06.py` (suite: 152 cases).

**Detector v0.5** (`workflowtrim/rules.py`, changes explained in the module docstring): S3 only when the job installs or builds something a cache speeds up (not `setup-go` v4+, not an explicit `cache` input, not when a Gradle action caches); S4 only for workflows that build/test/lint and are not release, deploy, security-scan or housekeeping workflows, tag-only `push` is exempt; S6 ignores tag-only `push`; a new **advisory** finding class (message starts with `advisory:`; `rules.is_advisory`) for explicit `cancel-in-progress: false` (S2), S4 with unclear purpose and explicit S8 retention above 30 days. Advisory findings are never repaired.

**Repair v0.10** (`workflowtrim/repair.py`): S2 keeps an explicit `cancel-in-progress: false` and is skipped when a comment mentions concurrency or cancelled runs; S8 is skipped when a job that `needs` the uploading job declares an `environment`; if the round-trip editor would change a job, step or command, repairs are applied one smell at a time and only those that keep the steps are kept; `check()` no longer counts a deliberately kept long retention as a remaining smell.

**Savings estimator** (`workflowtrim/savings.py`): `estimate_from_runs` additionally returns `by_conclusion` (jobs and minutes by job conclusion, with `cancelled_at_limit` for jobs that ran to the 360-minute limit, which is how GitHub reports a timeout), `S1_success_over`, and accepts `timeouts=` (hold-out) and `s1_job_filter=`.

**New experiments** (`experiments_v05/`; results in `experiments_v05/results/`, logs in `experiments_v05/logs/`; old results untouched): `rq1_sensitivity.py`, `rq2_v05_diagnostic.py` (post-hoc, development data, not an accuracy estimate), `rq4_split_holdout.py` (reproduces the published RQ4 from the historical v1.0 findings), `rq4_input_stability.py` (compares the S1/S2 inputs of RQ4 with the v0.6 findings; RQ4 itself is not recomputed with v0.6/v0.11), `rq3_v05_compare.py`, `rq3_advisory_counts.py`; RQ3 was re-run with `RQ3_SEED=2028 RQ3_REVIEW_PER_SMELL=10 python rq3_repair.py` in a scratch copy (see docs/status/EXPERIMENT_REPRODUCIBILITY.md and docs/status/EXPERIMENT_REPRODUCIBILITY_REPORT.md).

**Independent validation** (`experiments_v05/build_validation_package.py`, `build_repair_review_package.py`, `analyze_independent_validation.py`, `analyze_three_rater_validation.py`, `agreement.py`): builds the package for raters who are not authors and analyses the returned sheets. The `validation/PRIVATE_answer_key/` and the rater package are git-ignored. Three completed rater sheets, a 94-row adjudication file (79 final, 15 unresolved) and two 60-repair reviews now exist in `validation/`; their independence and the adjudication approval are **not documented** (see `docs/status/VALIDATION_STATUS.md`, `audit_evidence/`).

## Version 1.3 final (completion pass of 7 Dec 2026)

Same detector rules v0.6 and repair v0.11 (behaviour on well-formed workflows is unchanged; the RQ3 re-run reproduces the v0.6 results, see `PROJECT_COMPLETION_REPORT.md`). Added: local-file mode in the CLI (`--file`, `--repair`, `--write`), crash fixes for malformed `on:` values and unexpected API responses, UI error messages for API failures, validated repository names before they enter an `if:` expression (S5), `pyproject.toml`, tests moved to `tests/` (suite extended), `analyze_three_rater_validation.py` (three raters plus adjudication, results in `validation/results/`) and an evidence investigation of the 15 unresolved adjudication items (`validation/unresolved_items_investigation/`, proposals only, nothing applied). Status documents were corrected and moved to `docs/`.

## Repair v0.12 (8 Dec 2026)

Fixes found in an independent audit (`workflowtrim/repair.py`, tests in `tests/test_repair_v012.py`; detector rules unchanged, v0.6):

- **S2** adds `cancel-in-progress` only when the concurrency group is per branch, pull request or run (it contains `github.ref`, `head_ref`, `ref_name`, `run_id`, `run_number`, `sha` or a pull-request number); a group shared by all runs (`group: ci`, `deploy-prod`, `${{ github.workflow }}`) would cancel other branches' runs and deployments, so it is skipped.
- **S3** adds a setup-action cache only after an earlier `actions/checkout` into the root or into the directory of the lock file, and skips jobs that set the package manager's cache directory themselves (`npm_config_cache`, `YARN_CACHE_FOLDER`, `PIP_CACHE_DIR`, `GOMODCACHE`, `GRADLE_USER_HOME` and others).
- **S5** combines an existing job `if:` with the fork guard: `(<old>) && (<guard>)`.
- Files with CRLF line endings keep them; the diff contains only the repair lines.

**Re-run on the 9,128-file snapshot** (`experiments_v05/results/rq3_v12/`): the 24,551 findings of detector v0.6 (1,169 advisory) are unchanged; 18,002 repairs (S3: 543, 20 more skipped; S5: 1,344, 128 more repaired; S2 unchanged); all 7,609 files repaired for all smells pass every automatic check (parses, smells removed, steps unchanged, no new actionlint error, idempotent, no new smell); 97.9 % of repairs change only repair lines. No repair of v0.12 has been reviewed by a person.

**Baseline check** (`experiments_v05/run_khatami_original.py`, results in `experiments_v05/results/baseline_original_v12/`): the original check functions of the Khatami et al. detector (gha-ci-detector 0.0.3) give the same output as the transcription in `rq2_baseline.py` on all 400 file-smell pairs of the 100 recall files.

## Contributing and security

Reports of wrong findings or repairs are the most useful help: see [CONTRIBUTING.md](CONTRIBUTING.md) and the issue
forms. Report security problems privately as described in [SECURITY.md](SECURITY.md).

## Citation

Archived releases on Zenodo: v1.0 [10.5281/zenodo.23417010](https://doi.org/10.5281/zenodo.23417010) (16 Oct 2026), v1.1 [10.5281/zenodo.23422658](https://doi.org/10.5281/zenodo.23422658) (16 Oct 2026) and v1.2 [10.5281/zenodo.23517075](https://doi.org/10.5281/zenodo.23517075) (21 Oct 2026, latest; verified in the DataCite and GitHub release records on 1 Dec 2026). The audited working copy is not a release.

Version v1.0 (the version used for the results in the paper) is archived on Zenodo: [10.5281/zenodo.23417010](https://doi.org/10.5281/zenodo.23417010). To cite all versions, use [10.5281/zenodo.23417009](https://doi.org/10.5281/zenodo.23417009), which always resolves to the latest one. See [CITATION.cff](https://github.com/Ujjwalraj1808/workflowtrim/blob/main/CITATION.cff).

## License

The code is released under the [MIT License](https://github.com/Ujjwalraj1808/workflowtrim/blob/main/LICENSE). The workflow files in `rq2/files/` and `rq3/files/` and the run histories in `rq4/raw/` were collected from public GitHub repositories and remain under the licenses of those repositories; they are included only so that the study can be reproduced.

One snapshot, `rq3/files/DefinitelyTyped__DefinitelyTyped__CI.yml`, contains a GitHub token string. It is the DefinitelyTyped project's own intentionally public token (the file's comment says so, and it has no permissions on any repository); it is kept because the snapshot is part of the study data and is not a secret of this project.

## Authors

Ujjwal Raj, Vaibhav Mishra, Rishav Raj, Arvind Kumar  
School of Computer Applications and Technology, Galgotias University

Project idea and lead: Ujjwal Raj. The v1.4 development (packaging, GitHub Action, pull request creation, GitLab CI and Jenkins support, security rules, web app pages, documentation and demo) is by Ujjwal Raj.
