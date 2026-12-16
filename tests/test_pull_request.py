"""Pull request with the repairs (v1.4), against a fake GitHub that records every call. No network."""
import os
from datetime import datetime, timezone

import pytest
import yaml

from workflowtrim import pr
from workflowtrim.__main__ import main

SMELLY = "on: [push, pull_request]\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n"
CLEAN = ("on:\n  push:\n    branches: [main]\npermissions:\n  contents: read\njobs:\n  build:\n    runs-on: ubuntu-latest\n"
         "    timeout-minutes: 5\n    steps:\n      - run: make test\n")
NOW = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)


class FakeGitHub:
    def __init__(self, files, push=True, archived=False, pulls=(), fail=None):
        self.files, self.push, self.archived, self.pulls, self.fail = files, push, archived, list(pulls), fail
        self.calls = []

    def request(self, method, path, json=None, params=None, raw=False, missing_ok=False):
        self.calls.append((method, path, json, params))
        if self.fail and self.fail == (method, path):
            raise pr.PRError("refused")
        if (method, path) == ("GET", ""):
            return {"default_branch": "main", "permissions": {"push": self.push}, "archived": self.archived}
        if (method, path) == ("GET", "/git/ref/heads/main"):
            return {"object": {"sha": "base123456"}}
        if (method, path) == ("GET", "/contents/.github/workflows"):
            return [{"type": "file", "name": p.rsplit("/", 1)[1], "path": p} for p in self.files] + [
                {"type": "dir", "name": "sub", "path": ".github/workflows/sub"}]
        if method == "GET" and path.startswith("/contents/"):
            return self.files[path[len("/contents/"):]]
        if (method, path) == ("GET", "/pulls"):
            return self.pulls
        if (method, path) == ("POST", "/git/trees"):
            return {"sha": "tree1"}
        if (method, path) == ("POST", "/git/commits"):
            return {"sha": "commit1"}
        if (method, path) == ("POST", "/git/refs"):
            return {"ref": json["ref"]}
        if (method, path) == ("POST", "/pulls"):
            return {"html_url": "https://github.com/o/r/pull/7"}
        if method == "DELETE":
            return None
        raise AssertionError(f"unexpected call {method} {path}")

    def writes(self):
        return [(m, p) for m, p, _, _ in self.calls if m != "GET"]


def _files():
    return {".github/workflows/ci.yml": SMELLY, ".github/workflows/ok.yml": CLEAN}


def test_plan_reads_at_the_base_commit_and_writes_nothing():
    gh = FakeGitHub(_files())
    p = pr.plan("o/r", client=gh)
    assert (p.default_branch, p.base_sha, p.can_push) == ("main", "base123456", True)
    assert [c.path for c in p.ready] == [".github/workflows/ci.yml"]           # ok.yml has nothing to fix
    assert {s for s, _ in p.ready[0].applied} == {"S2", "S6"} and p.ready[0].ok
    assert all(params == {"ref": "base123456"} for m, path, _, params in gh.calls if path.startswith("/contents/"))
    assert gh.writes() == []


def test_s1_needs_run_history():
    durations = {"ci.yml": {"build": [2.0] * 20}}
    p = pr.plan("o/r", durations=durations, client=FakeGitHub(_files()))
    assert ("S1", "build") in p.ready[0].applied
    assert "timeout-minutes: 10" in p.ready[0].fixed


def test_create_makes_one_commit_on_a_new_branch_and_a_draft_pr():
    gh = FakeGitHub(_files())
    p = pr.plan("o/r", client=gh)
    assert pr.create(p, client=gh, now=NOW) == "https://github.com/o/r/pull/7"
    assert gh.writes() == [("POST", "/git/trees"), ("POST", "/git/commits"), ("POST", "/git/refs"), ("POST", "/pulls")]
    sent = {path: body for m, path, body, _ in gh.calls if m == "POST"}
    assert sent["/git/trees"]["base_tree"] == "base123456"
    assert sent["/git/trees"]["tree"] == [{"path": ".github/workflows/ci.yml", "mode": "100644", "type": "blob",
                                           "content": p.ready[0].fixed}]
    assert sent["/git/commits"]["parents"] == ["base123456"] and sent["/git/commits"]["tree"] == "tree1"
    assert sent["/git/refs"] == {"ref": "refs/heads/workflowtrim/fix-20261215-103000", "sha": "commit1"}
    pull = sent["/pulls"]
    assert (pull["head"], pull["base"], pull["draft"]) == ("workflowtrim/fix-20261215-103000", "main", True)
    assert "S2" in pull["title"] and "`.github/workflows/ci.yml`" in pull["body"] and "does not merge" in pull["body"]
    yaml.safe_load(sent["/git/trees"]["tree"][0]["content"])                   # the committed file is valid YAML


def test_a_file_that_fails_a_check_is_left_out(monkeypatch):
    real = pr.check
    monkeypatch.setattr(pr, "check", lambda o, f, a: {**real(o, f, a), "steps_unchanged": False})
    gh = FakeGitHub(_files())
    p = pr.plan("o/r", client=gh)
    assert p.changes and p.ready == []
    with pytest.raises(pr.PRError, match="no repair that passed"):
        pr.create(p, client=gh)
    assert gh.writes() == []


@pytest.mark.parametrize("kw, message", [({"push": False}, "cannot push"), ({"archived": True}, "archived"),
                                        ({"pulls": [{"html_url": "https://github.com/o/r/pull/3",
                                                     "head": {"ref": "workflowtrim/fix-1", "repo": {"full_name": "o/r"}}}]},
                                         "already open")])
def test_nothing_is_written_when_it_must_not_be(kw, message):
    gh = FakeGitHub(_files(), **kw)
    with pytest.raises(pr.PRError, match=message):
        pr.create(pr.plan("o/r", client=gh), client=gh)
    assert gh.writes() == []


def test_a_pr_from_a_fork_with_the_same_branch_name_does_not_block():
    fork_pr = {"html_url": "x", "head": {"ref": "workflowtrim/fix-1", "repo": {"full_name": "someone/r"}}}
    gh = FakeGitHub(_files(), pulls=[fork_pr])
    assert pr.create(pr.plan("o/r", client=gh), client=gh, now=NOW).endswith("/pull/7")


def test_branch_is_deleted_when_the_pr_cannot_be_opened():
    gh = FakeGitHub(_files(), fail=("POST", "/pulls"))
    with pytest.raises(pr.PRError):
        pr.create(pr.plan("o/r", client=gh), client=gh, now=NOW)
    assert gh.writes()[-1] == ("DELETE", "/git/refs/heads/workflowtrim/fix-20261215-103000")


class _Response:
    def __init__(self, status, payload, headers=None):
        self.status_code, self._payload, self.headers = status, payload, headers or {}
        self.text, self.content = str(payload), b"x"

    def json(self):
        return self._payload


def test_client_errors_explain_the_token_and_never_show_it(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token-value")
    monkeypatch.setattr(pr.requests, "request", lambda *a, **k: _Response(
        422, {"message": "refusing to allow a Personal Access Token to create or update workflow without `workflow` scope"}))
    with pytest.raises(pr.PRError) as e:
        pr.GitHub("o/r").request("POST", "/git/refs", json={})
    assert "Workflows: Read and write" in str(e.value) and "secret-token-value" not in str(e.value)
    monkeypatch.setattr(pr.requests, "request", lambda *a, **k: _Response(404, {"message": "Not Found"}))
    assert pr.GitHub("o/r").request("GET", "/contents/x", missing_ok=True) is None


@pytest.fixture
def cli(monkeypatch):
    gh = FakeGitHub(_files())
    monkeypatch.setattr(pr, "GitHub", lambda repo: gh)
    monkeypatch.setattr("workflowtrim.__main__.fetch_workflows", lambda repo: [("ci.yml", SMELLY)])
    return gh


def test_cli_preview_writes_nothing(cli, capsys):
    assert main(["o/r", "--pr"]) == 0
    out = capsys.readouterr().out
    assert "Pull request preview for o/r" in out and "+concurrency:" in out and "This is a preview" in out
    assert cli.writes() == []


def test_cli_create(cli, capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    assert main(["o/r", "--create-pr"]) == 0
    assert "Draft pull request opened: https://github.com/o/r/pull/7" in capsys.readouterr().out
    assert [p for m, p in cli.writes()][-1] == "/pulls"


def test_cli_create_reports_errors(cli, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    cli.push = False
    with pytest.raises(SystemExit, match="pull request not opened: the token cannot push"):
        main(["o/r", "--create-pr"])


@pytest.mark.parametrize("argv", [["o/r", "--create-pr"], ["--file", "x.yml", "--pr"], ["o/r", "--pr", "--json"],
                                  ["o/r", "--no-draft"]])
def test_cli_usage_errors(argv, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert "GITHUB_TOKEN" not in os.environ
    with pytest.raises(SystemExit):
        main(argv)
