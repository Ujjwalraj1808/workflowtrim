"""Security rules SEC1..SEC4 (v1.4, opt-in)."""
import json

from workflowtrim.__main__ import main
from workflowtrim.security import detect_security

BAD = """\
on: [pull_request_target, issues]
permissions: write-all
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
      - uses: someone/action@main
      - run: echo "${{ github.event.issue.title }}"
      - uses: actions/github-script@v7
        with:
          script: console.log("${{ github.head_ref }}")
  reuse:
    uses: org/repo/.github/workflows/x.yml@v1
"""
GOOD = """\
on: pull_request
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@0123456789012345678901234567890123456789
      - uses: ./.github/actions/local
      - uses: docker://alpine@sha256:0123456789012345678901234567890123456789012345678901234567890123
      - env:
          TITLE: ${{ github.event.issue.title }}
        run: echo "$TITLE"
"""


def test_bad_workflow():
    found = detect_security(BAD)
    hits = [(r, loc, msg.startswith("advisory: ")) for r, loc, msg, _ in found]
    assert ("SEC1", "build", False) in hits and ("SEC1", "build", True) in hits and ("SEC1", "reuse", False) in hits
    assert ("SEC2", "build", False) in hits and ("SEC3", "workflow", False) in hits
    assert [r for r, *_ in found].count("SEC4") == 2
    assert all(line > 0 for *_, line in found)


def test_good_and_unreadable():
    assert detect_security(GOOD) == []
    assert detect_security("a: [") == [] and detect_security("a: 1") == []


def test_target_alone_and_missing_permissions_are_advisory():
    found = detect_security("on: pull_request_target\njobs:\n  a:\n    steps:\n      - run: make\n")
    assert [(r, m.startswith("advisory: ")) for r, _, m, _ in found] == [("SEC2", True), ("SEC3", True)]


def test_cli_security_flag_and_sarif(tmp_path, capsys):
    path = tmp_path / "ci.yml"
    path.write_text(BAD, encoding="utf-8")
    assert main(["--file", str(path), "--json"]) == 0
    assert not [r for r in json.loads(capsys.readouterr().out) if r["smell"].startswith("SEC")]
    sarif = tmp_path / "o.sarif"
    assert main(["--file", str(path), "--security", "--sarif", str(sarif), "--fail-on", "finding"]) == 3
    assert "SEC4" in capsys.readouterr().out
    run = json.loads(sarif.read_text())["runs"][0]
    ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
    assert ids[-4:] == ["SEC1", "SEC2", "SEC3", "SEC4"]
    assert all(ids[r["ruleIndex"]] == r["ruleId"] for r in run["results"])
