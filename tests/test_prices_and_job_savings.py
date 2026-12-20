"""Price file, per-job savings and the CLI --savings option (v1.4). No network."""
import json

import pytest

from workflowtrim.__main__ import main
from workflowtrim.savings import RATES, _rate, estimate_from_runs, load_prices, s1_job_names

WF = """on: pull_request
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: make test
  slow:
    name: Slow ${{ matrix.v }}
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - run: make test
"""


def _job(name, start, minutes, conclusion, labels=("ubuntu-latest",)):
    return {"name": name, "conclusion": conclusion, "labels": list(labels),
            "started_at": f"2026-01-01T{start:02d}:00:00Z",
            "completed_at": f"2026-01-01T{start + minutes // 60:02d}:{minutes % 60:02d}:00Z"}


def _runs():
    run = lambda i, branch: {"id": i, "path": ".github/workflows/ci.yml", "head_branch": branch, "event": "push",  # noqa: E731
                             "created_at": "2026-01-01T00:00:00Z", "head_repository": {"full_name": "o/r"}}
    runs = [run(i, f"b{i}") for i in range(21)]
    jobs = {i: [_job("build", 1, 2, "success")] for i in range(20)}
    jobs[20] = [_job("build", 1, 70, "failure"), _job("slow", 1, 50, "failure")]
    return runs, jobs


def test_by_job_adds_up_to_the_total():
    runs, jobs = _runs()
    r = estimate_from_runs(runs, jobs, {"ci.yml": {"S1"}})
    assert r["by_job"] == [{"file": "ci.yml", "job": "build", "runs": 1, "minutes": 60.0, "cost_usd": 0.36},
                           {"file": "ci.yml", "job": "slow", "runs": 1, "minutes": 40.0, "cost_usd": 0.24}]
    assert r["minutes"] == sum(j["minutes"] for j in r["by_job"])


def test_only_jobs_that_have_s1_are_counted():
    runs, jobs = _runs()
    names = s1_job_names([("ci.yml", WF)], [("ci.yml", "build")])
    assert names == {"ci.yml": ["build"]}
    r = estimate_from_runs(runs, jobs, {"ci.yml": {"S1"}}, s1_job_names=names)
    assert [j["job"] for j in r["by_job"]] == ["build"]
    assert s1_job_names([("ci.yml", WF)], [("ci.yml", "slow")]) == {"ci.yml": ["Slow ${{ matrix.v }}"]}
    assert s1_job_names([("ci.yml", WF)], [("ci.yml", "none"), ("x.yml", "build")]) == {}


def test_prices_change_cost_not_minutes():
    runs, jobs = _runs()
    base = estimate_from_runs(runs, jobs, {"ci.yml": {"S1"}})
    double = estimate_from_runs(runs, jobs, {"ci.yml": {"S1"}}, prices={"linux": RATES["linux"] * 2})
    assert double["minutes"] == base["minutes"] and double["cost_usd"] == pytest.approx(2 * base["cost_usd"])


def test_rate_by_runner_label():
    prices = {"linux": 0.5, "ubuntu-8-cores": 0.02, "self-hosted": 0.0}
    assert _rate({"labels": ["ubuntu-latest"]}) == RATES["linux"]                 # no price file: list price
    assert _rate({"labels": ["ubuntu-latest"]}, prices) == 0.5
    assert _rate({"labels": ["Ubuntu-8-Cores"]}, prices) == 0.02
    assert _rate({"labels": ["self-hosted", "linux"]}, prices) == 0.0
    assert _rate({"labels": ["windows-latest"]}, prices) == RATES["windows"]      # not in the file: list price


@pytest.mark.parametrize("content", ["[1]", "{}", "{\"linux\": -1}", "{\"linux\": \"0.1\"}", "{\"linux\": true}", "nope"])
def test_bad_price_files(tmp_path, content):
    p = tmp_path / "p.json"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        load_prices(p)


def _fake_api(monkeypatch):
    runs, jobs = _runs()
    monkeypatch.setattr("workflowtrim.__main__.fetch_workflows", lambda repo: [("ci.yml", WF)])
    monkeypatch.setattr("workflowtrim.savings.fetch_runs", lambda repo, days, max_runs: [dict(r, conclusion="x") for r in runs])
    monkeypatch.setattr("workflowtrim.savings.fetch_jobs", lambda repo, run_id: jobs[run_id])


def test_cli_savings_text_and_json(tmp_path, monkeypatch, capsys):
    _fake_api(monkeypatch)
    assert main(["o/r", "--savings"]) == 0
    out = capsys.readouterr().out
    assert "from 21 completed runs" in out and "ci.yml: build" in out and "ci.yml: slow" not in out
    prices = tmp_path / "p.json"
    prices.write_text(json.dumps({"linux": 0.01}), encoding="utf-8")
    assert main(["o/r", "--savings", "--prices", str(prices), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["savings"]["cost_usd"] == 0.6 and {f["smell"] for f in data["findings"]} >= {"S1"}


@pytest.mark.parametrize("argv", [["--file", "x.yml", "--savings"], ["o/r", "--prices", "p.json"],
                                  ["o/r", "--savings", "--days", "0"]])
def test_cli_savings_usage_errors(argv):
    with pytest.raises(SystemExit):
        main(argv)


def test_cli_bad_price_file_makes_no_api_call(tmp_path, monkeypatch):
    monkeypatch.setattr("workflowtrim.__main__.fetch_workflows", lambda repo: pytest.fail("API called"))
    with pytest.raises(SystemExit, match="--prices"):
        main(["o/r", "--savings", "--prices", str(tmp_path / "missing.json")])
