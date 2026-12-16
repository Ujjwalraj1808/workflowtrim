"""CLI: a local file that is not valid workflow YAML is reported as an input error (exit 1), never as a clean
file with 0 findings. The detector itself (`rules.detect`) is unchanged and still returns [] for such text."""
import json

from workflowtrim.__main__ import main
from workflowtrim.rules import detect

BROKEN = "on: [push\njobs: {\n"          # YAML syntax error
NOT_A_MAPPING = "- just\n- a list\n"     # valid YAML, but not a workflow
GOOD = "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_syntax_error_is_reported_and_exits_1(tmp_path, capsys):
    rc = main(["--file", _write(tmp_path, "bad.yml", BROKEN)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert "not analysed" in err and "bad.yml" in err
    assert "0 finding(s)" not in out


def test_top_level_list_is_reported_and_exits_1(tmp_path, capsys):
    assert main(["--file", _write(tmp_path, "list.yml", NOT_A_MAPPING)]) == 1
    assert "not analysed" in capsys.readouterr().err


def test_good_file_is_still_scanned_next_to_a_broken_one(tmp_path, capsys):
    rc = main(["--file", _write(tmp_path, "bad.yml", BROKEN), "--file", _write(tmp_path, "ok.yml", GOOD)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert "ok.yml: 2 finding(s)" in out           # S1 (no timeout) and an advisory S4
    assert "bad.yml" in err


def test_json_output_stays_a_findings_list(tmp_path, capsys):
    rc = main(["--file", _write(tmp_path, "bad.yml", BROKEN), "--file", _write(tmp_path, "ok.yml", GOOD), "--json"])
    out, err = capsys.readouterr()
    assert rc == 1
    data = json.loads(out)
    assert sorted(r["smell"] for r in data) == ["S1", "S4"]
    assert "bad.yml" in err


def test_repair_is_not_attempted_on_a_broken_file(tmp_path, capsys):
    assert main(["--file", _write(tmp_path, "bad.yml", BROKEN), "--repair"]) == 1
    assert "Repairs:" not in capsys.readouterr().out


def test_detector_behaviour_is_unchanged():
    assert detect(BROKEN) == [] and detect(NOT_A_MAPPING) == []


NO_JOBS = "hello: world\n"                     # valid YAML mapping, but not a workflow (no `jobs:`)


def test_mapping_without_jobs_is_not_reported_as_clean(tmp_path, capsys):
    rc = main(["--file", _write(tmp_path, "config.yml", NO_JOBS)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert "0 finding(s)" not in out
    assert "config.yml" in err and "no `jobs:` section" in err and "not valid workflow YAML" not in err


def test_mapping_without_jobs_in_dir_scan(tmp_path, capsys):
    _write(tmp_path, "config.yml", NO_JOBS)
    _write(tmp_path, "ok.yml", GOOD)
    rc = main(["--dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert "ok.yml: 2 finding(s)" in out and "config.yml" in err


def test_syntax_error_message_is_unchanged(tmp_path, capsys):
    main(["--file", _write(tmp_path, "bad.yml", BROKEN)])
    assert "not valid workflow YAML" in capsys.readouterr().err


def test_detector_still_returns_nothing_for_a_mapping_without_jobs():
    assert detect(NO_JOBS) == []
