"""Streamlit app: the GitLab CI / Jenkins page (v1.4). No network."""
import os

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def _check(system, text, minutes=None):
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.radio[0].set_value(system).run()
    at.text_area[0].set_value(text)
    if minutes:
        at.number_input[0].set_value(minutes)
    at.button[0].click().run()
    assert not at.exception
    return at


def test_gitlab_findings_and_repair():
    at = _check("GitLab CI", "build:\n  script: [npm ci]\n", minutes=15)
    assert len(at.dataframe) == 1 and "timeout: 15m" in at.code[0].value and "+  interruptible: true" in at.code[0].value
    assert any("S4" in m.value for m in at.markdown)


def test_jenkins_repair_without_minutes_leaves_s1():
    at = _check("Jenkins", "pipeline {\n  agent any\n  stages { stage('a') { steps { sh 'make' } } }\n}\n")
    assert "disableConcurrentBuilds" in at.code[0].value and "timeout(" not in at.code[0].value


@pytest.mark.parametrize("system, text, kind, message", [
    ("Jenkins", "hello", "error", "does not look like"), ("GitLab CI", "", "warning", "Upload or paste")])
def test_bad_input(system, text, kind, message):
    at = _check(system, text)
    assert message in getattr(at, kind)[0].value
