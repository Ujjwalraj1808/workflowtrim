"""Regression tests for repair v0.12 (unsafe cases found in the independent audit of Dec 2026)."""
import pytest

from workflowtrim.repair import check, repair

JOB = "jobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"


# ---------------------------------------------------------------- S2: shared concurrency groups
@pytest.mark.parametrize("conc", ["concurrency:\n  group: ci\n", "concurrency: deploy-prod\n",
                                  "concurrency:\n  group: ${{ github.workflow }}\n"])
def test_s2_shared_group_is_not_given_cancellation(conc):
    text = "on: pull_request\n" + conc + JOB + "      - run: make test\n"
    assert repair(text, smells={"S2"}) == (text, [])


@pytest.mark.parametrize("group", ["${{ github.workflow }}-${{ github.ref }}", "pr-${{ github.event.pull_request.number }}",
                                   "x-${{ github.head_ref || github.run_id }}", "${{ github.ref_name }}"])
def test_s2_per_pr_group_is_still_repaired(group):
    text = f"on: pull_request\nconcurrency:\n  group: {group}\n" + JOB + "      - run: make test\n"
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [("S2", "workflow")] and f"group: {group}" in fixed


# ---------------------------------------------------------------- S3: lock file must exist when setup runs
def test_s3_setup_before_checkout_is_skipped():
    text = ("on: pull_request\n" + JOB + "      - uses: actions/setup-node@v4\n        with:\n          node-version: 20\n"
            "      - uses: actions/checkout@v4\n      - run: npm ci\n")
    assert repair(text, smells={"S3"}) == (text, [])


def test_s3_sources_downloaded_after_setup_is_skipped():
    """apache/echarts source-release.yml: the lock file arrives with a later download-artifact step."""
    text = ("on: release\n" + JOB + "      - uses: actions/setup-node@v4\n"
            "      - uses: actions/download-artifact@v4\n        with:\n          path: tmp/src\n"
            "      - run: npm ci\n        working-directory: tmp/src\n")
    assert repair(text, smells={"S3"}) == (text, [])


def test_s3_checkout_into_subdirectory_matching_install_dir_is_repaired():
    text = ("on: pull_request\n" + JOB + "      - uses: actions/checkout@v4\n        with:\n          path: src\n"
            "      - uses: actions/setup-node@v4\n      - run: cd src && npm ci\n")
    fixed, applied = repair(text, smells={"S3"})
    assert applied == [("S3", "t")] and "cache-dependency-path: src/package-lock.json" in fixed


def test_s3_checkout_into_other_directory_is_skipped():
    text = ("on: pull_request\n" + JOB + "      - uses: actions/checkout@v4\n        with:\n          path: src\n"
            "      - uses: actions/setup-node@v4\n      - run: npm ci\n")
    assert repair(text, smells={"S3"}) == (text, [])


def test_s3_java_with_checkout_in_subdirectory_is_repaired():
    """setup-java hashes **/pom.xml, so a checkout into any directory provides the file."""
    text = ("on: push\n" + JOB + "      - uses: actions/checkout@v4\n        with:\n          path: app\n"
            "      - uses: actions/setup-java@v4\n        with:\n          distribution: temurin\n          java-version: 21\n"
            "      - run: cd app && ./mvnw package\n")
    fixed, applied = repair(text, smells={"S3"})
    assert applied == [("S3", "t")] and "cache: maven" in fixed


def test_s3_redirected_npm_cache_is_respected():
    """NousResearch/hermes-agent: a signed release build points npm at a fresh cache directory on purpose."""
    text = ("on: workflow_dispatch\n" + JOB + "      - uses: actions/checkout@v4\n      - uses: actions/setup-node@v4\n"
            "      - run: echo \"npm_config_cache=$RUNNER_TEMP/npm-cache\" >> \"$GITHUB_ENV\"\n      - run: npm ci\n")
    assert repair(text, smells={"S3"}) == (text, [])


def test_s3_ordinary_case_still_repaired():
    text = "on: pull_request\n" + JOB + "      - uses: actions/checkout@v4\n      - uses: actions/setup-node@v4\n      - run: npm ci\n"
    fixed, applied = repair(text, smells={"S3"})
    assert applied == [("S3", "t")] and "cache: npm" in fixed


# ---------------------------------------------------------------- S5: jobs with their own condition
def test_s5_job_with_own_if_is_guarded_and_condition_kept():
    text = ("on:\n  schedule:\n    - cron: '0 0 * * *'\njobs:\n  a:\n    runs-on: ubuntu-latest\n"
            "    if: github.actor != 'bot'\n    steps:\n      - run: echo a\n"
            "  b:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo b\n")
    fixed, applied = repair(text, repo="o/r", smells={"S5"})
    assert sorted(applied) == [("S5", "a"), ("S5", "b")]
    assert "(github.actor != 'bot') && (github.event_name != 'schedule' || github.repository == 'o/r')" in fixed
    assert check(text, fixed, applied)["steps_unchanged"]


def test_s5_expression_wrapper_is_unwrapped():
    text = ("on:\n  schedule:\n    - cron: '0 0 * * *'\njobs:\n  a:\n    runs-on: ubuntu-latest\n"
            "    if: ${{ always() }}\n    steps:\n      - run: echo a\n")
    fixed, _ = repair(text, repo="o/r", smells={"S5"})
    assert "(always()) && (github.event_name != 'schedule'" in fixed
    assert repair(fixed, repo="o/r", smells={"S5"}) == (fixed, [])   # idempotent


# ---------------------------------------------------------------- CRLF
def test_crlf_file_keeps_line_endings_and_diff_is_minimal():
    lf = "on:\n  pull_request:\n" + JOB + "      - uses: actions/upload-artifact@v4\n        with:\n          name: a\n          path: b\n"
    crlf = lf.replace("\n", "\r\n")
    fixed, applied = repair(crlf, smells={"S8"})
    assert applied == [("S8", "t")]
    assert fixed.count("\r\n") == fixed.count("\n")
    changed = [l for l in fixed.split("\r\n") if l not in crlf.split("\r\n")]
    assert changed == ["          retention-days: 7"]
