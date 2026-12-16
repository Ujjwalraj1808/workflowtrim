"""SARIF 2.1.0 output (v1.4): structure, levels, paths and the CLI --sarif option."""
import json
import os

import pytest

from workflowtrim.__main__ import main
from workflowtrim.sarif import SMELLS, to_sarif

WF = """on: [push, pull_request]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - run: make test
"""


def _finding(**kw):
    base = {"repo": None, "file": "ci.yml", "smell": "S1", "location": "build",
            "message": "no timeout-minutes (default 360 min)", "advisory": False, "line": 3}
    base.update(kw)
    return base


def test_log_structure_follows_sarif_2_1_0(tmp_path):
    log = to_sarif([_finding(file=str(tmp_path / "ci.yml"))], base=str(tmp_path))
    assert log["version"] == "2.1.0" and log["$schema"].endswith("sarif-2.1.0.json")
    run, = log["runs"]
    driver = run["tool"]["driver"]
    assert driver["name"] == "WorkflowTrim"
    assert [r["id"] for r in driver["rules"]] == list(SMELLS) == [f"S{i}" for i in range(1, 9)]
    for rule in driver["rules"]:
        assert rule["shortDescription"]["text"] and rule["fullDescription"]["text"]
    res, = run["results"]
    assert res["ruleId"] == "S1" and driver["rules"][res["ruleIndex"]]["id"] == "S1"
    assert res["level"] == "warning" and res["message"]["text"] == "build: no timeout-minutes (default 360 min)"
    loc = res["locations"][0]["physicalLocation"]
    assert loc == {"artifactLocation": {"uri": "ci.yml"}, "region": {"startLine": 3}}
    json.dumps(log)                                            # serialisable


def test_advisory_is_a_note_without_the_prefix():
    res = to_sarif([_finding(smell="S4", location="on.push", advisory=True,
                             message="advisory: no paths / paths-ignore filter")])["runs"][0]["results"][0]
    assert res["level"] == "note" and res["message"]["text"] == "on.push: no paths / paths-ignore filter"


def test_paths(tmp_path):
    inside = str(tmp_path / ".github" / "workflows" / "ci.yml")
    uri = lambda f, **kw: to_sarif([_finding(file=f)], **kw)["runs"][0]["results"][0][  # noqa: E731
        "locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri(inside, base=str(tmp_path)) == ".github/workflows/ci.yml"       # forward slashes, relative
    assert uri(inside, base=str(tmp_path / "other")).startswith("file:///")     # outside the base: absolute URI
    assert uri("ci.yml", remote=True) == ".github/workflows/ci.yml"            # repository scan: bare name


def test_missing_line_falls_back_to_line_1():
    res = to_sarif([_finding(line=None)])["runs"][0]["results"][0]
    assert res["locations"][0]["physicalLocation"]["region"] == {"startLine": 1}


def test_empty_results():
    assert to_sarif([])["runs"][0]["results"] == []


def test_cli_writes_sarif(tmp_path, monkeypatch, capsys):
    wfdir = tmp_path / ".github" / "workflows"
    wfdir.mkdir(parents=True)
    (wfdir / "ci.yml").write_text(WF, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["--dir", os.path.join(".github", "workflows"), "--sarif", "out.sarif", "--fail-on", "finding"]) == 3
    assert "SARIF written: out.sarif" in capsys.readouterr().err
    results = json.loads((tmp_path / "out.sarif").read_text(encoding="utf-8"))["runs"][0]["results"]
    got = {(r["ruleId"], r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            r["locations"][0]["physicalLocation"]["region"]["startLine"]) for r in results}
    assert ("S1", ".github/workflows/ci.yml", 3) in got and ("S7", ".github/workflows/ci.yml", 3) in got


def test_cli_unwritable_sarif_path(tmp_path):
    p = tmp_path / "ci.yml"
    p.write_text(WF, encoding="utf-8")
    with pytest.raises(SystemExit, match="cannot write the SARIF file"):
        main(["--file", str(p), "--sarif", str(tmp_path / "missing" / "out.sarif")])


def test_repository_scan_writes_sarif(tmp_path, monkeypatch):
    monkeypatch.setattr("workflowtrim.__main__.fetch_workflows", lambda repo: [("ci.yml", WF)])
    out = tmp_path / "r.sarif"
    assert main(["owner/name", "--sarif", str(out)]) == 0
    uris = {r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            for r in json.loads(out.read_text(encoding="utf-8"))["runs"][0]["results"]}
    assert uris == {".github/workflows/ci.yml"}
    monkeypatch.setattr("workflowtrim.__main__.fetch_workflows", lambda repo: [])
    assert main(["owner/name", "--sarif", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["runs"][0]["results"] == []
