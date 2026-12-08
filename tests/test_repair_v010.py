"""Regression tests for repair v0.10 (S2 keeps decisions, S8 approval guard, steps-preserving safety net)."""
from workflowtrim.repair import check, repair
from workflowtrim.rules import detect


def doc(on="pull_request", extra="", steps="      - run: echo hi\n"):
    return f"name: CI\non: {on}\n{extra}jobs:\n  j:\n    runs-on: ubuntu-latest\n    steps:\n{steps}"


# ---------------------------------------------------------------- S2
def test_s2_explicit_false_is_not_overwritten():
    text = doc(extra="concurrency:\n  group: g\n  cancel-in-progress: false\n")
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [] and fixed == text


def test_s2_explicit_string_false_is_not_overwritten():
    text = doc(extra="concurrency:\n  group: g\n  cancel-in-progress: 'false'\n")
    assert repair(text, smells={"S2"}) == (text, [])


def test_s2_group_without_cancel_setting_still_gets_pr_only_cancel():
    text = doc(extra="concurrency:\n  group: g-${{ github.head_ref }}\n")
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [("S2", "workflow")] and "cancel-in-progress" in fixed and "group: g-${{ github.head_ref }}" in fixed


def test_s2_comment_about_concurrency_blocks_the_repair():
    text = doc(extra="# concurrency removed on purpose: cancelled required checks blocked pull requests\n")
    assert repair(text, smells={"S2"}) == (text, [])
    text = doc(extra="# concurrency:\n#   cancel-in-progress: true\n")
    assert repair(text, smells={"S2"}) == (text, [])


def test_s2_unrelated_workflow_is_still_repaired_and_idempotent():
    text = doc()
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [("S2", "workflow")]
    assert repair(fixed, smells={"S2"}) == (fixed, [])
    assert all(check(text, fixed, applied).values())


# ---------------------------------------------------------------- S8
def test_s8_artifact_needed_by_approval_gated_job_is_not_shortened():
    text = ("on: push\njobs:\n  build:\n    runs-on: x\n    steps:\n      - uses: actions/upload-artifact@v4\n"
            "        with:\n          name: vsix\n  publish:\n    needs: build\n    environment: production\n"
            "    runs-on: x\n    steps:\n      - run: echo publish\n")
    assert repair(text, smells={"S8"}) == (text, [])


def test_s8_plain_artifact_is_still_shortened():
    text = ("on: push\njobs:\n  build:\n    runs-on: x\n    steps:\n      - uses: actions/upload-artifact@v4\n"
            "        with:\n          name: a\n")
    fixed, applied = repair(text, smells={"S8"})
    assert applied == [("S8", "build")] and "retention-days: 7" in fixed


# ---------------------------------------------------------------- safety net
LITERAL_COMMENT = """name: Eval
on: pull_request
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - run: |
          echo start
          # keep this line exactly
          echo end
"""


def test_repair_never_changes_commands_or_steps():
    for timeout in (None, 30):
        fixed, applied = repair(LITERAL_COMMENT, repo="o/r", default_branch="main", timeout=timeout)
        assert check(LITERAL_COMMENT, fixed, applied)["steps_unchanged"]
        assert "# keep this line exactly" in fixed


def test_repair_is_idempotent_for_every_smell_together():
    text = ("on:\n  push:\n  pull_request:\n  schedule:\n    - cron: '0 0 * * *'\njobs:\n  b:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - uses: actions/checkout@v4\n      - uses: actions/setup-node@v4\n      - run: npm ci\n"
            "      - uses: actions/upload-artifact@v4\n        with:\n          name: d\n")
    fixed, applied = repair(text, repo="o/r", default_branch="main", timeout=20)
    assert applied
    again, applied2 = repair(fixed, repo="o/r", default_branch="main", timeout=20)
    assert applied2 == [] and again == fixed
    assert all(check(text, fixed, applied).values())
    assert not [f for f in detect(fixed) if f[0] in {"S1", "S2", "S3", "S6", "S8"} and "advisory" not in f[2]]
