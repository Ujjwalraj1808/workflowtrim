"""Streamlit UI smoke tests with Streamlit's AppTest (no network, no token). v1.3 final: API errors are shown as
messages instead of a traceback."""
import os
from unittest import mock

import pytest
import requests

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def _run(side_effect):
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.text_input[0].set_value("owner/name")
    with mock.patch("workflowtrim.fetch.fetch_workflows", side_effect=side_effect):
        at.button[0].click().run()
    return at


def _http_error(status):
    r = requests.Response()
    r.status_code = status
    return requests.HTTPError(response=r)


def test_app_renders_without_exception():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value == "WorkflowTrim"


def test_invalid_repository_is_rejected():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].set_value("../etc/passwd")
    at.button[0].click().run()
    assert at.error and "owner/name" in at.error[0].value
    assert not at.exception


def test_http_403_is_reported_with_token_hint():
    at = _run(_http_error(403))
    assert not at.exception
    assert at.error and "403" in at.error[0].value and "GITHUB_TOKEN" in at.error[0].value


def test_network_error_is_reported():
    at = _run(requests.ConnectionError("offline"))
    assert not at.exception
    assert at.error and "Network error" in at.error[0].value
