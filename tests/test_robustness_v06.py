"""Regression tests for the 6 Dec 2026 audit (detector v0.6, repair v0.11):
malformed workflow shapes must not crash a batch run, S7 reads a string `fetch-depth: '0'`,
and a job-level `cancel-in-progress: false` is an advisory S2 finding."""
import pytest

from workflowtrim.repair import check, repair
from workflowtrim.rules import detect, is_advisory

BASE = "on: [push, pull_request]\njobs:\n  a:\n    runs-on: x\n    steps:\n{steps}"


def smells(text):
    return {(s, loc) for s, loc, _ in detect(text)}


@pytest.mark.parametrize("steps", [
    "      - uses: actions/setup-node@v4\n        with: x\n",
    "      - uses: actions/setup-python@v5\n        with: [a]\n      - run: pip install -r requirements.txt\n",
    "      - uses: actions/upload-artifact@v4\n        with: x\n",
    "      - uses: actions/checkout@v4\n        with: 5\n",
])
def test_non_mapping_with_does_not_crash_and_is_left_alone(steps):
    text = BASE.format(steps=steps)
    detect(text)
    fixed, _ = repair(text, repo="o/r", default_branch="main", timeout=10)
    assert "with: x" in fixed or "with: [a]" in fixed or "with: 5" in fixed


@pytest.mark.parametrize("text", [
    "on: push\njobs:\n  - a\n",
    "on: push\njobs: text\n",
    "on: push\njobs:\n",
    "on: push\njobs:\n  a: null\n",
])
def test_malformed_jobs_do_not_crash_detect_repair_or_check(text):
    detect(text)
    fixed, applied = repair(text, repo="o/r", default_branch="main", timeout=10)
    check(text, fixed, applied)


def test_s7_detects_string_zero_and_int_zero():
    for value in ("0", "'0'", "\"0\""):
        text = BASE.format(steps=f"      - uses: actions/checkout@v4\n        with:\n          fetch-depth: {value}\n")
        assert ("S7", "a") in smells(text)
    shallow = BASE.format(steps="      - uses: actions/checkout@v4\n        with:\n          fetch-depth: 1\n")
    assert ("S7", "a") not in smells(shallow)


def test_s2_job_level_explicit_false_is_advisory():
    text = ("on: pull_request\njobs:\n  a:\n    runs-on: x\n    concurrency:\n      group: g\n"
            "      cancel-in-progress: false\n    steps:\n      - run: x\n")
    (f,) = [f for f in detect(text) if f[0] == "S2"]
    assert is_advisory(f[2])


def test_s2_job_without_any_concurrency_is_still_a_finding():
    text = "on: pull_request\njobs:\n  a:\n    runs-on: x\n    steps:\n      - run: x\n"
    (f,) = [f for f in detect(text) if f[0] == "S2"]
    assert not is_advisory(f[2])
