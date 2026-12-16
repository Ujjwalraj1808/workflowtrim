"""The tool against recorded GitHub API answers (v1.4): real response shapes, no network and no token.
The answers are in tests/fixtures/github; tests/record_github_fixtures.py records them again."""
import json
from pathlib import Path

import pytest
from record_github_fixtures import key

from workflowtrim import fetch, savings
from workflowtrim.__main__ import main

FIXTURES = Path(__file__).parent / "fixtures" / "github"
PROFILE = "Ujjwalraj1808/Ujjwalraj1808"           # one scheduled workflow
TOOL = "Ujjwalraj1808/workflowtrim"               # pull-request runs with several jobs


class Recorded:
    def __init__(self, entry):
        self.status_code = entry["status"]
        self.headers = entry["headers"]
        self.text = entry.get("text", "")
        self._json = entry.get("json")

    def json(self):
        return self._json

    def raise_for_status(self):
        assert self.status_code < 400


@pytest.fixture
def replay(monkeypatch):
    """Serve the recorded answers; a request that was not recorded fails the test."""
    def use(name):
        responses = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["responses"]
        monkeypatch.setattr(fetch.requests, "get", lambda url, headers, timeout: Recorded(responses[key(url)]))
        return responses
    return use


def test_workflow_files_are_read(replay):
    replay("profile")
    (name, text), = fetch.fetch_workflows(PROFILE)
    assert name == "update-stats.yml" and text.lstrip().startswith(("name:", "#", "on:"))


def test_repository_without_workflows_on_its_default_branch(replay):
    replay("workflowtrim")                        # main had no .github/workflows when this was recorded (404)
    assert fetch.fetch_workflows(TOOL) == []


def test_runs_and_jobs_have_the_fields_the_estimate_reads(replay):
    replay("workflowtrim")
    runs = savings.fetch_runs(TOOL, days=90, max_runs=30)
    jobs = [j for run in runs for j in savings.fetch_jobs(TOOL, run["id"])]
    assert runs and all(run["path"].endswith(".yml") and run["event"] and run["created_at"] for run in runs)
    assert jobs and all(j["name"] and j["labels"] and j["started_at"] and j["completed_at"] for j in jobs)


def test_estimate_from_recorded_runs(replay):
    responses = replay("workflowtrim")
    result = savings.estimate(TOOL, {"ci.yml": {"S1", "S2"}}, days=90, max_runs=30)
    assert result["runs"] == 7 and result["minutes"] == 0 and result["by_job"] == []      # nothing was wasted
    # job_minutes, added up here from the recorded timestamps
    jobs = [j for k, v in responses.items() if k.split("?")[0].endswith("/jobs") for j in v["json"]["jobs"]]
    seconds = sum((savings._ts(j["completed_at"]) - savings._ts(j["started_at"])).total_seconds() for j in jobs)
    assert result["job_minutes"] == round(seconds / 60, 1) == 16.1


def test_scan_with_savings_end_to_end(replay, capsys):
    replay("profile")
    assert main([PROFILE, "--savings", "--max-runs", "30", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(f["smell"], f["file"], f["line"]) for f in data["findings"]] == [("S5", "update-stats.yml", 6)]
    assert (data["savings"]["runs"], data["savings"]["minutes"]) == (10, 0)
    # The ten jobs took 87 s = 1.45 min exactly, a rounding tie: Python 3.12+ sum() (compensated) gives 1.45 -> 1.4,
    # plain float addition on Python 3.10 / 3.11 gives 1.4500000000000002 -> 1.5. savings.py stays as it is.
    assert data["savings"]["job_minutes"] in (1.4, 1.5)


def test_fixtures_hold_no_user_data():
    for path in FIXTURES.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        for field in ('"actor"', '"head_commit"', '"email"', '"login"', "ghp_", "github_pat_"):
            assert field not in text, f"{field} in {path.name}"
