"""Streamlit app (v1.4): a failing run-history download is a warning, not a traceback, and advisory findings are
listed but neither counted as smells nor passed to the savings estimate. No network, no token."""
import os
from unittest import mock

import pytest
import requests

from workflowtrim.rules import detect, is_advisory

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
st = pytest.importorskip("streamlit")
APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
REPO = "wt-test/app-v14"

# S2 only as an advisory finding (explicit cancel-in-progress: false); S1 (no timeout) and S8 (repairable) present
ADVISORY_ONLY_S2 = """on: pull_request
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: false
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: make
      - uses: actions/upload-artifact@v4
        with:
          name: dist
          path: dist/
"""
EMPTY_SAVINGS = {"runs": 0, "from": None, "to": None, "timeouts": {}, "minutes": 0.0, "cost_usd": 0.0,
                 "S1": {"jobs": 0, "minutes": 0.0, "cost_usd": 0.0},
                 "S2": {"overlaps": 0, "minutes": 0.0, "cost_usd": 0.0}, "job_durations": {}}


@pytest.fixture(autouse=True)
def _clear_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()                      # never leave test results in the app's disk cache


def _branch_response():
    r = mock.Mock()
    r.json.return_value = {"default_branch": "main"}
    r.raise_for_status.return_value = None
    return r


def _run(estimate):
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.text_input[0].set_value(REPO)
    with mock.patch("workflowtrim.fetch.fetch_workflows", return_value=[("ci.yml", ADVISORY_ONLY_S2)]), \
         mock.patch("requests.get", return_value=_branch_response()), \
         mock.patch("workflowtrim.savings.estimate", estimate):
        at.button[0].click().run()
    return at


def _http_error(status):
    r = requests.Response()
    r.status_code = status
    return requests.HTTPError(response=r)


@pytest.mark.parametrize("error", [_http_error(403), requests.ConnectionError("offline"),
                                   SystemExit("GitHub API rate limit reached. Set GITHUB_TOKEN (see README) and retry.")])
def test_run_history_failure_is_a_warning(error):
    at = _run(mock.Mock(side_effect=error))
    assert not at.exception
    assert at.warning and "Run history could not be read" in at.warning[0].value
    assert any(m.label == "Est. waste" and m.value == "n/a" for m in at.metric)
    assert any(e.label.startswith("ci.yml") for e in at.expander)        # repairs without S1 are still offered


def test_403_in_run_history_keeps_the_token_hint():
    at = _run(mock.Mock(side_effect=_http_error(403)))
    assert "GITHUB_TOKEN" in at.warning[0].value


def test_advisory_findings_are_not_counted_or_priced():
    estimate = mock.Mock(return_value=EMPTY_SAVINGS)
    at = _run(estimate)
    assert not at.exception
    smells_by_file = estimate.call_args.args[1]
    assert "S2" not in smells_by_file.get("ci.yml", [])                  # advisory S2 is not priced as waste
    assert "S1" in smells_by_file["ci.yml"]
    n_waste = sum(not is_advisory(msg) for _, _, msg in detect(ADVISORY_ONLY_S2))
    n_advisory = sum(is_advisory(msg) for _, _, msg in detect(ADVISORY_ONLY_S2))
    assert n_advisory >= 1
    found = next(m for m in at.metric if m.label == "Smells found")
    assert found.value == str(n_waste)
