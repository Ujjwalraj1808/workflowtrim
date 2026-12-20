"""Unsafe or ineffective repairs found by the Dec 2026 audit."""
import pytest

from workflowtrim import repair as r
from workflowtrim.platforms.gitlab import check_gitlab, repair_gitlab
from workflowtrim.platforms.jenkins import detect_jenkins, repair_jenkins

ANCHOR = "build: &b\n  stage: build\n  script:\n    - make\ndeploy_prod:\n  <<: *b\n  stage: deploy\n"
EXTENDS = "build:\n  stage: build\n  script:\n    - make\ndeploy_prod:\n  extends: build\n  stage: deploy\n"


@pytest.mark.parametrize("text", [ANCHOR, EXTENDS])
def test_gitlab_deploy_that_inherits_is_not_made_interruptible(text):
    fixed, applied, left = repair_gitlab(text)
    assert "interruptible" not in fixed
    assert "S2" not in [s for s, _ in applied] and "S2" in [s for s, *_ in left]


def test_gitlab_check_rejects_an_inherited_cancellable_deploy():
    bad = EXTENDS.replace("  stage: build\n", "  stage: build\n  interruptible: true\n")
    assert check_gitlab(EXTENDS, bad, [])["no_deploy_made_cancellable"] is False


def _wf(on, extra=""):
    return f"on: {on}\n{extra}jobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make\n"


@pytest.mark.parametrize("extra", ["", "concurrency: ${{ github.workflow }}-${{ github.ref }}\n"])
def test_no_s2_repair_for_a_reusable_workflow_keyed_on_the_workflow_name(extra):
    _, applied = r.repair(_wf("[pull_request, workflow_call]", extra))
    assert "S2" not in [s for s, _ in applied]


def test_s5_skips_a_condition_with_two_expressions():
    text = ("on: [schedule]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    if: ${{ a }} && ${{ b }}\n"
            "    steps:\n      - run: make\n")
    _, applied = r.repair(text, repo="o/r")
    assert "S5" not in [s for s, _ in applied]


@pytest.mark.parametrize("ref, old", [("v1", True), ("v2", True), ("v3", False), ("v5.0.1", False), ("main", False),
                                      ("0a5c61591373683505ea898e09a3ea4f39ef2b9c", False)])
def test_old_setup_go_has_no_cache_input(ref, old):
    assert r._too_old_to_cache("actions/setup-go", f"actions/setup-go@{ref}") is old


def test_jenkins_step_timeout_does_not_hide_a_missing_pipeline_timeout():
    text = ("pipeline {\n  agent any\n  stages {\n    stage('a') {\n      steps {\n"
            "        timeout(time: 1) { sh 'make' }\n      }\n    }\n  }\n}\n")
    assert "S1" in [f[0] for f in detect_jenkins(text)]
    fixed, _, _ = repair_jenkins(text, timeout=20)
    assert "S1" not in [f[0] for f in detect_jenkins(fixed)]
