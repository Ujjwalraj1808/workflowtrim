"""actionlint failures (v1.4): a missing binary, a timeout, an unexpected exit code or unreadable output raise
ActionlintError and are never read as "no new actionlint error". CLI and app turn it into a message."""
import os
import subprocess
from unittest import mock

import pytest
import requests

from workflowtrim import repair as R
from workflowtrim.__main__ import main

GOOD = "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n"


@pytest.fixture(autouse=True)
def _fresh_cache():
    R.actionlint_errors.cache_clear()
    yield
    R.actionlint_errors.cache_clear()


def _completed(rc, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=["actionlint"], returncode=rc, stdout=stdout, stderr=stderr)


def test_real_actionlint_still_works():
    assert R.actionlint_errors(GOOD) == set()
    bad = GOOD.replace("runs-on: ubuntu-latest", "runs-on: ubuntu-latest\n    timeout-minutes: soon")
    assert R.actionlint_errors(bad)                       # a real error is reported


def test_error_class_is_a_runtime_error():
    assert issubclass(R.ActionlintError, RuntimeError)    # old callers that catch RuntimeError keep working


def test_missing_binary():
    with mock.patch.object(R.shutil, "which", return_value=None):
        with pytest.raises(R.ActionlintError, match="not found"):
            R.actionlint_errors(GOOD + "# 1")


def test_timeout():
    with mock.patch.object(R.subprocess, "run", side_effect=subprocess.TimeoutExpired("actionlint", 60)):
        with pytest.raises(R.ActionlintError, match="did not finish"):
            R.actionlint_errors(GOOD + "# 2")


def test_unexpected_exit_code_is_not_read_as_no_errors():
    """Before v1.4 a crash (exit 3, empty stdout) returned set(), i.e. "no error", and the check passed."""
    with mock.patch.object(R.subprocess, "run", return_value=_completed(3, stderr="fatal: boom")):
        with pytest.raises(R.ActionlintError, match=r"exit code 3\): fatal: boom"):
            R.actionlint_errors(GOOD + "# 3")


def test_exit_code_1_lists_errors():
    out = '[{"kind": "syntax-check", "message": "bad"}]'
    with mock.patch.object(R.subprocess, "run", return_value=_completed(1, stdout=out)):
        assert R.actionlint_errors(GOOD + "# 4") == {("syntax-check", "bad")}


def test_unreadable_output():
    with mock.patch.object(R.subprocess, "run", return_value=_completed(0, stdout="not json")):
        with pytest.raises(R.ActionlintError, match="could not be read"):
            R.actionlint_errors(GOOD + "# 5")


def test_check_does_not_pass_when_actionlint_fails():
    fixed, applied = R.repair(GOOD, timeout=10)
    with mock.patch.object(R, "actionlint_errors", side_effect=R.ActionlintError("x")):
        with pytest.raises(R.ActionlintError):
            R.check(GOOD, fixed, applied)


def test_cli_reports_a_clean_error(tmp_path):
    p = tmp_path / "ci.yml"
    p.write_text(GOOD, encoding="utf-8")
    with mock.patch.object(R, "actionlint_errors", side_effect=R.ActionlintError("actionlint not found on PATH")):
        with pytest.raises(SystemExit) as e:
            main(["--file", str(p), "--repair", "--timeout", "10"])
    assert "cannot check the repair" in str(e.value) and "not found" in str(e.value)


def test_app_offers_no_unchecked_repair():
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    st = pytest.importorskip("streamlit")
    app = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
    wf = GOOD + "      - uses: actions/upload-artifact@v4\n        with:\n          name: d\n          path: d/\n"
    branch = mock.Mock()
    branch.json.return_value = {"default_branch": "main"}
    st.cache_data.clear()
    try:
        at = AppTest.from_file(app, default_timeout=60)
        at.run()
        at.text_input[0].set_value("wt-test/actionlint")
        with mock.patch("workflowtrim.fetch.fetch_workflows", return_value=[("ci.yml", wf)]), \
             mock.patch("requests.get", return_value=branch), \
             mock.patch("workflowtrim.savings.estimate", side_effect=requests.ConnectionError("offline")), \
             mock.patch.object(R, "actionlint_errors", side_effect=R.ActionlintError("actionlint not found on PATH")):
            at.button[0].click().run()
    finally:
        st.cache_data.clear()
    assert not at.exception
    assert any("safety check could not run" in e.value for e in at.error)
    assert not at.expander                                 # no repair is shown or downloadable
