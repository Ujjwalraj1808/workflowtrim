"""S2 safety regression tests (v1.3 audit, Priority 1): the repair must never overwrite what the
developers wrote about cancellation, must be idempotent, and must change nothing else."""
import pytest

from workflowtrim.repair import check, repair

HEAD = "name: CI\non: pull_request\n"
JOB = "jobs:\n  j:\n    runs-on: ubuntu-latest\n{job_extra}    steps:\n      - run: echo hi\n"


def doc(workflow_extra="", job_extra=""):
    return HEAD + workflow_extra + JOB.format(job_extra=job_extra)


@pytest.mark.parametrize("value", ["false", "False", "FALSE", "'false'", "\"false\"", "'False'"])
def test_explicit_false_spellings_are_kept(value):
    text = doc(f"concurrency:\n  group: g\n  cancel-in-progress: {value}\n")
    assert repair(text, smells={"S2"}) == (text, [])


@pytest.mark.parametrize("value", [
    "true",
    "${{ github.event_name == 'pull_request' }}",
    "${{ github.ref != 'refs/heads/main' }}",
    "${{ false }}",   # an expression is the developers' own decision, even when it evaluates to false
])
def test_existing_cancel_value_is_kept_verbatim(value):
    text = doc(f"concurrency:\n  group: g\n  cancel-in-progress: {value}\n")
    assert repair(text, smells={"S2"}) == (text, [])


def test_missing_key_gets_pull_request_only_cancel_and_keeps_group():
    text = doc("concurrency:\n  group: my-group-${{ github.ref }}\n")
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [("S2", "workflow")]
    assert "group: my-group-${{ github.ref }}" in fixed
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in fixed


def test_no_concurrency_at_all_adds_block_and_changes_nothing_else():
    text = doc()
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [("S2", "workflow")]
    removed = [l for l in text.splitlines() if l not in fixed.splitlines()]
    assert removed == []                       # nothing of the original was removed or edited
    assert check(text, fixed, applied)["steps_unchanged"]


def test_string_form_group_is_preserved():
    text = doc("concurrency: build-${{ github.ref }}\n")
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [("S2", "workflow")]
    assert "build-${{ github.ref }}" in fixed


def test_push_only_workflow_is_never_changed():
    text = "name: CI\non: push\n" + JOB.format(job_extra="")
    assert repair(text, smells={"S2"}) == (text, [])


def test_idempotent():
    once, _ = repair(doc(), smells={"S2"})
    assert repair(once, smells={"S2"}) == (once, [])


def test_job_level_explicit_false_is_not_overridden():
    """A job that says cancel-in-progress: false (e.g. a deploy job) is a developer decision.
    The workflow-level cancel must not be added over it."""
    text = doc(job_extra="    concurrency:\n      group: deploy\n      cancel-in-progress: false\n")
    fixed, applied = repair(text, smells={"S2"})
    assert applied == [] and fixed == text


def test_job_level_cancel_expression_is_kept():
    text = doc(job_extra="    concurrency:\n      group: j\n      cancel-in-progress: true\n")
    assert repair(text, smells={"S2"}) == (text, [])
