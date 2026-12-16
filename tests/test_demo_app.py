"""The public demo entry point: no token, so the run history is not read."""
import os
from unittest import mock

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo", "streamlit_app.py")


def test_demo_analyzes_without_reading_history(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("WORKFLOWTRIM_DEMO", "1")
    workflow = "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make\n"
    response = mock.Mock()
    response.json.return_value = {"default_branch": "main"}
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.text_input[0].set_value("wt-test/demo")
    at.checkbox[0].check()
    estimate = mock.Mock(side_effect=AssertionError("history must not be read"))
    with mock.patch("workflowtrim.fetch.fetch_workflows", return_value=[("ci.yml", workflow)]), \
         mock.patch("requests.get", return_value=response), mock.patch("workflowtrim.savings.estimate", estimate):
        at.button[0].click().run()
    assert not at.exception and "does not read the run history" in at.info[0].value
    assert any("Security" in s.value for s in at.subheader)
