"""Streamlit app: the trend chart of remembered scans (v1.4). No network."""
import os
from unittest import mock

import pytest

from workflowtrim import history

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
st = pytest.importorskip("streamlit")
APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
REPO = "wt-test/trend"
SMELLY = "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make\n"
FIXED = ("on:\n  push:\n    branches: [main]\npermissions:\n  contents: read\njobs:\n  a:\n    runs-on: ubuntu-latest\n"
         "    timeout-minutes: 5\n    steps:\n      - run: make\n")
EMPTY = {"runs": 0, "from": None, "to": None, "timeouts": {}, "minutes": 0.0, "cost_usd": 0.0,
         "S1": {"jobs": 0, "minutes": 0.0, "cost_usd": 0.0}, "S2": {"overlaps": 0, "minutes": 0.0, "cost_usd": 0.0},
         "job_durations": {}}


@pytest.fixture(autouse=True)
def _clear_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _scan(text):
    response = mock.Mock()
    response.json.return_value = {"default_branch": "main"}
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.text_input[0].set_value(REPO)
    with mock.patch("workflowtrim.fetch.fetch_workflows", return_value=[("ci.yml", text)]), \
         mock.patch("requests.get", return_value=response), mock.patch("workflowtrim.savings.estimate", return_value=EMPTY):
        at.button[0].click().run()
    assert not at.exception
    return at


def test_first_scan_is_saved_and_second_shows_the_trend():
    first = _scan(SMELLY)
    assert "First scan" in first.info[0].value and len(first.get("vega_lite_chart")) == 1      # only the bar chart
    second = _scan(FIXED)
    assert len(second.get("vega_lite_chart")) == 2          # the bar chart and the trend line chart
    assert "2 scans" in [c.value for c in second.caption if "scans" in c.value][0]
    assert [s["findings"] for s in history.rows(os.environ["WORKFLOWTRIM_HISTORY"], REPO)][0] > 0


def test_public_demo_keeps_no_history_by_default(monkeypatch):
    monkeypatch.delenv("WORKFLOWTRIM_HISTORY")
    monkeypatch.setenv("WORKFLOWTRIM_DEMO", "1")
    at = _scan(SMELLY)
    assert not [s for s in at.subheader if s.value == "Trend"]


def test_unwritable_history_is_a_warning(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKFLOWTRIM_HISTORY", str(tmp_path / "no_such_folder" / "h.db"))
    at = _scan(SMELLY)
    assert "history could not be saved" in at.warning[0].value
