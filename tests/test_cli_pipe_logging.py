"""CLI: a closed output pipe ends quietly (exit 1, no traceback); -v / -vv logging on stderr (v1.4)."""
import errno
import json
import subprocess  # nosec B404
import sys
from pathlib import Path

import pytest

from workflowtrim import fetch
from workflowtrim.__main__ import _Stdout, main

ROOT = Path(__file__).resolve().parents[1]
WF = "on: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n"


class _Broken:
    def __init__(self, err):
        self.err = err

    def write(self, text):
        raise OSError(self.err, "pipe")

    def flush(self):
        pass


def test_stdout_wrapper_maps_pipe_errors_only():
    with pytest.raises(BrokenPipeError):
        _Stdout(_Broken(errno.EINVAL)).write("x")            # Windows: closed pipe shows as EINVAL
    with pytest.raises(BrokenPipeError):
        _Stdout(_Broken(errno.EPIPE)).write("x")
    with pytest.raises(OSError) as e:
        _Stdout(_Broken(errno.ENOSPC)).write("x")             # any other error is not hidden
    assert not isinstance(e.value, BrokenPipeError)


def test_main_returns_1_when_output_reader_stops(tmp_path, monkeypatch):
    p = tmp_path / "ci.yml"
    p.write_text(WF, encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", _Broken(errno.EINVAL))
    assert main(["--file", str(p)]) == 1
    assert isinstance(sys.stdout, _Broken)                     # the real stdout is put back


def test_closed_pipe_in_a_real_process(tmp_path):
    jobs = "".join(f"  job{i}:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n" for i in range(3000))
    p = tmp_path / "big.yml"
    p.write_text("on: push\njobs:\n" + jobs, encoding="utf-8")   # about 3,000 lines of findings: more than a pipe holds
    proc = subprocess.Popen([sys.executable, "-m", "workflowtrim", "--file", str(p)], cwd=ROOT,  # nosec B603
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    proc.stdout.readline()
    proc.stdout.close()                                         # the reader stops, as `| head -1` does
    err = proc.stderr.read().decode("utf-8", "replace")
    assert proc.wait(timeout=120) == 1
    assert "Traceback" not in err and "Errno" not in err


def test_default_is_quiet_and_v_logs_to_stderr(tmp_path, capsys):
    p = tmp_path / "ci.yml"
    p.write_text(WF, encoding="utf-8")
    main(["--file", str(p), "--json"])
    assert "workflowtrim INFO" not in capsys.readouterr().err
    main(["--file", str(p), "--json", "-v"])
    out, err = capsys.readouterr()
    assert "workflowtrim INFO" in err and "finding(s)" in err
    assert json.loads(out)                                      # stdout stays pure JSON


def test_vv_logs_api_calls_without_the_token(monkeypatch, capsys):
    class Resp:
        status_code = 200
        headers = {"x-ratelimit-remaining": "4999"}
        text = "[]"

        def json(self):
            return []

        def raise_for_status(self):
            pass

    monkeypatch.setenv("GITHUB_TOKEN", "secret-token-value")
    monkeypatch.setattr(fetch.requests, "get", lambda url, headers, timeout: Resp())
    assert main(["owner/name", "-vv"]) == 0
    err = capsys.readouterr().err
    assert "workflowtrim DEBUG: GET https://api.github.com/repos/owner/name" in err and "4999" in err
    assert "secret-token-value" not in err


def test_retry_messages_go_to_stderr(monkeypatch, capsys):
    calls = []

    class Resp:
        def __init__(self, code):
            self.status_code, self.headers, self.text = code, {}, ""

    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch.requests, "get",
                        lambda url, headers, timeout: calls.append(1) or Resp(502 if len(calls) == 1 else 200))
    assert fetch._get_with_backoff("https://api.github.com/x", {}).status_code == 200
    out, err = capsys.readouterr()
    assert out == "" and "GitHub server error 502" in err
