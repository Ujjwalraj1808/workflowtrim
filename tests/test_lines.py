"""Line numbers of findings (v1.4): detect_with_lines adds the 1-based line of the job or trigger key;
detect itself is unchanged."""
import json

from workflowtrim.__main__ import main
from workflowtrim.lines import detect_with_lines
from workflowtrim.rules import detect

WF = """# CI
name: CI

on:
  push:
  pull_request:
    branches: [main]
  schedule:
    - cron: "0 3 * * *"

jobs:
  # the build
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-node@v4
      - run: npm ci
      - uses: actions/upload-artifact@v4
        with:
          name: dist
          path: dist/
  workflow:
    runs-on: ubuntu-latest
    steps:
      - run: echo a job that is called "workflow"
"""


def _lines(text):
    return {(s, loc): line for s, loc, _, line in detect_with_lines(text)}


def test_each_smell_points_at_its_key():
    got = _lines(WF)
    assert got[("S1", "build")] == 13 and got[("S3", "build")] == 13
    assert got[("S7", "build")] == 13 and got[("S8", "build")] == 13
    assert got[("S1", "workflow")] == 25                        # a job named "workflow" is still a job
    assert got[("S2", "workflow")] == 6                         # the pull_request trigger
    assert got[("S5", "workflow")] == 8                         # the schedule trigger
    assert got[("S6", "on.push")] == 5


def test_list_and_string_triggers():
    lst = "on: [push,\n  pull_request]\njobs:\n  a:\n    runs-on: u\n    steps:\n      - run: make test\n"
    got = _lines(lst)
    assert got[("S6", "on.push")] == 1 and got[("S2", "workflow")] == 2 and got[("S1", "a")] == 4
    one = "on: pull_request\njobs:\n  a:\n    runs-on: u\n    steps:\n      - run: make test\n"
    assert _lines(one)[("S2", "workflow")] == 1


def test_true_key_for_on():
    wf = "true:\n  pull_request:\njobs:\n  a:\n    runs-on: u\n    steps:\n      - run: make\n"
    assert _lines(wf)[("S2", "workflow")] == 2


def test_detect_is_unchanged():
    assert [f[:3] for f in detect_with_lines(WF)] == detect(WF)
    assert detect_with_lines("on: [push\n") == [] == detect("on: [push\n")


def test_cli_text_and_json(tmp_path, capsys):
    p = tmp_path / "ci.yml"
    p.write_text(WF, encoding="utf-8")
    assert main(["--file", str(p)]) == 0
    assert f"{p}:13" in capsys.readouterr().out
    assert main(["--file", str(p), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {(r["smell"], r["location"], r["line"]) for r in data} >= {("S1", "build", 13), ("S6", "on.push", 5)}
