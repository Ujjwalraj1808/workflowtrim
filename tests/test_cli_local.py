"""CLI tests (v1.3 final): local-file scan, repair preview, --write, JSON output and input errors.
No network is used."""
import json

import pytest

from workflowtrim.__main__ import main

SAMPLE = """name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 20
      - run: npm ci
      - run: npm test
      - uses: actions/upload-artifact@v4
        with:
          name: report
          path: report/
"""


@pytest.fixture
def sample(tmp_path):
    p = tmp_path / "ci.yml"
    p.write_text(SAMPLE, encoding="utf-8")
    return p


def test_local_scan_reports_findings(sample, capsys):
    assert main(["--file", str(sample)]) == 0
    out = capsys.readouterr().out
    for smell in ("S1", "S2", "S3", "S6", "S8"):
        assert smell in out


def test_local_scan_json(sample, capsys):
    assert main(["--file", str(sample), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {d["smell"] for d in data} >= {"S1", "S2", "S3", "S6", "S8"}
    assert all("advisory" in d for d in data)


def test_repair_preview_does_not_touch_the_original(sample, capsys):
    before = sample.read_text(encoding="utf-8")
    code = main(["--file", str(sample), "--repair", "--branch", "main", "--timeout", "15", "--target-repo", "o/r"])
    out = capsys.readouterr().out
    assert code == 0
    assert "timeout-minutes: 15" in out and "cache: npm" in out and "retention-days: 7" in out
    assert "Preview only" in out
    assert sample.read_text(encoding="utf-8") == before
    assert not (sample.parent / "ci.repaired.yml").exists()


def test_write_saves_repaired_copy_next_to_original(sample, capsys):
    before = sample.read_text(encoding="utf-8")
    assert main(["--file", str(sample), "--write", "--branch", "main", "--timeout", "15"]) == 0
    repaired = sample.parent / "ci.repaired.yml"
    assert repaired.exists()
    assert "retention-days: 7" in repaired.read_text(encoding="utf-8")
    assert sample.read_text(encoding="utf-8") == before


def test_repaired_file_is_idempotent(sample, capsys):
    main(["--file", str(sample), "--write", "--branch", "main", "--timeout", "15"])
    capsys.readouterr()
    repaired = sample.parent / "ci.repaired.yml"
    assert main(["--file", str(repaired), "--repair", "--branch", "main", "--timeout", "15"]) == 0
    assert "No automatic repair is proposed" in capsys.readouterr().out


def test_bom_file_is_read(tmp_path, capsys):
    p = tmp_path / "bom.yml"
    p.write_bytes(b"\xef\xbb\xbf" + SAMPLE.encode("utf-8"))
    assert main(["--file", str(p), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)


def test_missing_file_is_a_clean_error(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["--file", str(tmp_path / "nope.yml")])
    assert "cannot read" in str(e.value)


def test_invalid_target_repo_is_rejected(sample):
    with pytest.raises(SystemExit) as e:
        main(["--file", str(sample), "--repair", "--target-repo", "o/r' || true || '"])
    assert "owner/name" in str(e.value)


def test_s5_repair_never_embeds_an_unvalidated_repo_name():
    from workflowtrim.repair import repair
    text = "on:\n  schedule:\n    - cron: '0 0 * * *'\njobs:\n  a:\n    runs-on: x\n    steps:\n      - run: echo\n"
    fixed, applied = repair(text, repo="o/r' || true || '")
    assert ("S5", "a") not in applied and "|| true" not in fixed
    fixed, applied = repair(text, repo="o/r")
    assert ("S5", "a") in applied and "github.repository == 'o/r'" in fixed


def test_invalid_repository_and_mixed_arguments():
    with pytest.raises(SystemExit):
        main(["../etc/passwd"])
    with pytest.raises(SystemExit):
        main(["a/b", "--file", "x.yml"])      # argparse error
    with pytest.raises(SystemExit):
        main(["a/b", "--repair"])


def test_no_arguments_prints_usage_and_returns_1(capsys):
    assert main([]) == 1
    assert "python -m workflowtrim" in capsys.readouterr().out
