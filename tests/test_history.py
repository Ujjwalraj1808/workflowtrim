"""Scan history in SQLite (v1.4): --history and --show-history."""
import json

import pytest

from workflowtrim import history
from workflowtrim.__main__ import main

SMELLY = "on: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n"
FIXED = SMELLY.replace("    runs-on: ubuntu-latest\n", "    runs-on: ubuntu-latest\n    timeout-minutes: 5\n")


@pytest.fixture
def project(tmp_path):
    d = tmp_path / "workflows"
    d.mkdir()
    (d / "ci.yml").write_text(SMELLY, encoding="utf-8")
    return d, str(tmp_path / "h.db")


def test_trend_of_a_folder(project, capsys):
    d, db = project
    assert main(["--dir", str(d), "--history", db]) == 0
    assert "first scan" in capsys.readouterr().err
    (d / "ci.yml").write_text(FIXED, encoding="utf-8")
    assert main(["--dir", str(d), "--history", db, "--json"]) == 0
    out, err = capsys.readouterr()
    json.loads(out)                                             # stdout stays pure JSON
    assert "(-1): S1 -1" in err
    first, second = history.rows(db)
    assert first["by_smell"]["S1"] == 1 and "S1" not in second["by_smell"]
    assert first["files"] == 1 and first["minutes"] is None and first["target"] == str(d)


def test_show_history_filters_by_target_and_does_not_scan(project, tmp_path, capsys):
    d, db = project
    other = tmp_path / "other.yml"
    other.write_text(SMELLY, encoding="utf-8")
    main(["--dir", str(d), "--history", db])
    main(["--file", str(other), "--history", db])
    capsys.readouterr()
    assert main(["--history", db, "--show-history", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 2
    assert main(["--dir", str(d), "--history", db, "--show-history"]) == 0
    out = capsys.readouterr().out
    assert str(d) in out and "other.yml" not in out
    assert len(history.rows(db)) == 2                            # showing stores nothing


def test_repository_scan_stores_savings(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("workflowtrim.__main__.fetch_workflows", lambda repo: [("ci.yml", SMELLY)])
    monkeypatch.setattr("workflowtrim.__main__._savings",
                        lambda *a: {"runs": 0, "minutes": 12.5, "cost_usd": 0.07, "by_job": [], "from": None, "to": None,
                                    "S1": {"minutes": 12.5, "cost_usd": 0.07}, "S2": {"minutes": 0, "cost_usd": 0}})
    db = str(tmp_path / "h.db")
    assert main(["o/r", "--savings", "--history", db]) == 0
    row, = history.rows(db, "o/r")
    assert (row["minutes"], row["cost_usd"]) == (12.5, 0.07)


def test_not_saved_when_a_file_cannot_be_analysed(project, capsys):
    d, db = project
    (d / "bad.yml").write_text("on: [push\n", encoding="utf-8")
    assert main(["--dir", str(d), "--history", db]) == 1
    assert "not saved" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="no history file"):
        main(["--history", db, "--show-history"])


def test_history_errors(project, tmp_path):
    d, _ = project
    not_a_db = tmp_path / "x.db"
    not_a_db.write_text("this is not a database, but a long enough text file " * 20, encoding="utf-8")
    with pytest.raises(SystemExit, match="cannot write"):
        main(["--dir", str(d), "--history", str(not_a_db)])
    with pytest.raises(SystemExit, match="cannot read"):
        main(["--history", str(not_a_db), "--show-history"])
    with pytest.raises(SystemExit):
        main(["--show-history"])


def test_advisory_findings_are_counted_apart(tmp_path):
    results = [{"smell": "S1", "advisory": False}, {"smell": "S4", "advisory": True}]
    row, previous = history.record(str(tmp_path / "h.db"), "t", 1, results)
    assert previous is None and row["findings"] == 1 and row["advisory"] == 1 and row["by_smell"] == {"S1": 1}
