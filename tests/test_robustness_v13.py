"""v1.3 final: malformed `on:` shapes must not crash the detector or the repair (found by fuzzing), and
fetch_workflows tolerates an unexpected API response. No network is used."""
import pytest

from workflowtrim import fetch
from workflowtrim.repair import check, repair
from workflowtrim.rules import detect

JOBS = "jobs:\n  a:\n    runs-on: x\n    steps:\n      - run: echo hi\n"

MALFORMED_ON = ["on: [ {a: 1} ]\n", "on: 5\n", "on: 1.5\n", "on:\n  - [nested]\n", "on: null\n", "on: [push, {x: 1}]\n"]


@pytest.mark.parametrize("head", MALFORMED_ON)
def test_malformed_on_does_not_crash(head):
    text = head + JOBS
    detect(text)
    fixed, applied = repair(text, repo="o/r", default_branch="main", timeout=15)
    if applied:
        assert all(check(text, fixed, applied).values())


def test_list_on_with_a_non_string_entry_keeps_the_valid_events():
    findings = detect("on: [push, {x: 1}, pull_request]\n" + JOBS)
    assert any(s == "S6" for s, _, _ in findings)


EMPTY_LIKE = ["", "hello", "- a\n- b\n", "on:\n\tpush:\n", "jobs:\n", "jobs: []\n"]


@pytest.mark.parametrize("text", EMPTY_LIKE)
def test_non_workflow_inputs_are_ignored(text):
    assert detect(text) == []
    assert repair(text, repo="o/r", default_branch="main", timeout=15)[1] == []


class _Resp:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code, self._payload, self.text, self.headers = status, payload, text, {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise fetch.requests.HTTPError(response=self)


def test_fetch_returns_empty_when_workflows_path_is_a_file(monkeypatch):
    monkeypatch.setattr(fetch, "_get_with_backoff", lambda url, headers: _Resp(payload={"type": "file", "name": "x"}))
    assert fetch.fetch_workflows("o/r") == []


def test_fetch_returns_empty_on_404(monkeypatch):
    monkeypatch.setattr(fetch, "_get_with_backoff", lambda url, headers: _Resp(status=404))
    assert fetch.fetch_workflows("o/r") == []


def test_fetch_downloads_only_yaml_files(monkeypatch):
    listing = [{"type": "file", "name": "ci.yml", "url": "u1"}, {"type": "file", "name": "README.md", "url": "u2"},
               {"type": "dir", "name": "sub.yml", "url": "u3"}]

    def fake(url, headers):
        return _Resp(payload=listing) if url.endswith("/contents/.github/workflows") else _Resp(text="on: push\n")

    monkeypatch.setattr(fetch, "_get_with_backoff", fake)
    assert fetch.fetch_workflows("o/r") == [("ci.yml", "on: push\n")]
