"""CLI --dir and --fail-on (v1.4)."""
import json

import pytest

from workflowtrim.__main__ import main

CLEAN = """on: push
permissions:
  contents: read
jobs:
  a:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - run: echo hello
"""
SMELLY = CLEAN.replace("    timeout-minutes: 5\n", "")                     # S1
ADVISORY_ONLY = """on: pull_request
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: false
jobs:
  a:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - run: echo hello
"""


@pytest.fixture
def wfdir(tmp_path):
    d = tmp_path / "workflows"
    d.mkdir()
    (d / "a.yml").write_text(SMELLY, encoding="utf-8")
    (d / "b.yaml").write_text(CLEAN, encoding="utf-8")
    (d / "notes.txt").write_text("not a workflow", encoding="utf-8")
    (d / "a.repaired.yml").write_text(CLEAN, encoding="utf-8")            # output of --write: skipped
    (d / "sub").mkdir()
    (d / "sub" / "c.yml").write_text(SMELLY, encoding="utf-8")            # subfolder: skipped, as on GitHub
    return d


def test_dir_scans_yml_and_yaml_only(wfdir, capsys):
    assert main(["--dir", str(wfdir), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {r["file"] for r in data} == {str(wfdir / "a.yml"), str(wfdir / "b.yaml")}   # the rest is skipped
    assert {r["file"] for r in data if not r["advisory"]} == {str(wfdir / "a.yml")}      # only a.yml has a smell


def test_dir_reports_each_file(wfdir, capsys):
    main(["--dir", str(wfdir)])
    out = capsys.readouterr().out
    assert f"{wfdir / 'a.yml'}:" in out and f"{wfdir / 'b.yaml'}:" in out
    assert "repaired" not in out and "c.yml" not in out and "notes" not in out


def test_dir_errors(tmp_path):
    with pytest.raises(SystemExit, match="not a folder"):
        main(["--dir", str(tmp_path / "missing")])
    with pytest.raises(SystemExit, match="no \\*.yml"):
        main(["--dir", str(tmp_path)])
    with pytest.raises(SystemExit):
        main(["owner/name", "--dir", str(tmp_path)])                      # repository and folder together


def test_dir_and_file_together_scan_each_file_once(wfdir, capsys):
    main(["--file", str(wfdir / "a.yml"), "--dir", str(wfdir), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert [r["smell"] for r in data if r["file"].endswith("a.yml") and not r["advisory"]] == ["S1"]


def test_fail_on_finding(tmp_path):
    smelly, clean = tmp_path / "s.yml", tmp_path / "c.yml"
    smelly.write_text(SMELLY, encoding="utf-8")
    clean.write_text(CLEAN, encoding="utf-8")
    assert main(["--file", str(smelly)]) == 0                               # default: findings do not fail
    assert main(["--file", str(smelly), "--fail-on", "finding"]) == 3
    assert main(["--file", str(clean), "--fail-on", "finding"]) == 0


def test_fail_on_finding_ignores_advisory_but_any_does_not(tmp_path):
    p = tmp_path / "adv.yml"
    p.write_text(ADVISORY_ONLY, encoding="utf-8")
    assert main(["--file", str(p), "--fail-on", "finding"]) == 0
    assert main(["--file", str(p), "--fail-on", "any"]) == 3


def test_input_error_wins_over_fail_on(tmp_path):
    bad, smelly = tmp_path / "bad.yml", tmp_path / "s.yml"
    bad.write_text("on: [push\n", encoding="utf-8")
    smelly.write_text(SMELLY, encoding="utf-8")
    assert main(["--file", str(bad), "--file", str(smelly), "--fail-on", "finding"]) == 1


def test_fail_on_rejects_other_values(tmp_path):
    p = tmp_path / "c.yml"
    p.write_text(CLEAN, encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--file", str(p), "--fail-on", "everything"])
