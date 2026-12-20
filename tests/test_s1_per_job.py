"""S1 per-job timeouts (v1.4): a long job must not get a timeout derived from the short jobs of its file.
The study path (timeouts_from_runs, estimate_from_runs) is unchanged and still gives one value per file."""
from datetime import datetime, timedelta

from workflowtrim.__main__ import main
from workflowtrim.repair import check, repair
from workflowtrim.savings import job_durations, job_timeouts, timeouts_from_runs

WF = """on: push
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - run: make lint
  e2e:
    name: End-to-end
    runs-on: ubuntu-latest
    steps:
      - run: make e2e
  test:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
    steps:
      - run: make test
  call:
    uses: ./.github/workflows/reusable.yml
"""
T0 = datetime(2026, 10, 1)


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _history(n_runs=25, jobs=(("lint", 3), ("End-to-end", 45))):
    """n_runs runs of ci.yml; each run has the given (reported name, minutes) jobs, all successful."""
    runs, jobs_by_run = [], {}
    for i in range(n_runs):
        start = T0 + timedelta(hours=i)
        runs.append({"id": i, "path": ".github/workflows/ci.yml@refs/heads/main".split("@")[0]})
        jobs_by_run[i] = [{"name": name, "conclusion": "success", "started_at": _iso(start),
                           "completed_at": _iso(start + timedelta(minutes=m))} for name, m in jobs]
    return runs, jobs_by_run


def test_audit_probe_long_job_keeps_a_long_timeout():
    """Audit probe: 24 jobs of 3 min and 1 of 45 min per run. Per file this gave 10 min for every job."""
    jobs = [(f"lint{k}", 3) for k in range(24)] + [("End-to-end", 45)]
    runs, by_run = _history(25, jobs)
    completed = [{"file": "ci.yml", "jobs": [{"conclusion": "success",
                  "start": T0, "end": T0 + timedelta(minutes=m)} for _, m in jobs]} for _ in runs]
    assert timeouts_from_runs(completed) == {"ci.yml": 10}          # old per-file value: would cut the 45-min job
    per_job = job_timeouts(WF, job_durations(runs, by_run)["ci.yml"])
    assert per_job == {"e2e": 68}                                     # ceil(1.5 x 45); lint* are not jobs of WF


def test_each_job_gets_its_own_value():
    runs, by_run = _history(25, (("lint", 3), ("End-to-end", 45), ("test (ubuntu-latest)", 8),
                                 ("test (windows-latest)", 16)))
    t = job_timeouts(WF, job_durations(runs, by_run)["ci.yml"])
    assert t == {"lint": 10, "e2e": 68, "test": 24}                   # matrix variants pooled: 1.5 x P95(8, 16)


def test_too_few_runs_gives_no_timeout():
    runs, by_run = _history(19)
    assert job_timeouts(WF, job_durations(runs, by_run)["ci.yml"]) == {}


def test_failed_jobs_do_not_count():
    runs, by_run = _history(25)
    for jobs in by_run.values():
        jobs[1]["conclusion"] = "failure"
    assert job_timeouts(WF, job_durations(runs, by_run)["ci.yml"]) == {"lint": 10}


def test_ambiguous_names_are_not_used():
    wf = "on: push\njobs:\n  a:\n    name: build ${{ matrix.x }}\n    runs-on: u\n    steps: [{run: x}]\n" \
         "  b:\n    name: build ${{ matrix.y }}\n    runs-on: u\n    steps: [{run: x}]\n"
    runs, by_run = _history(25, (("build 1", 5),))
    assert job_timeouts(wf, job_durations(runs, by_run)["ci.yml"]) == {}


def test_repair_applies_per_job_values_and_passes_checks():
    fixed, applied = repair(WF, timeout={"lint": 10, "e2e": 68})
    assert ("S1", "lint") in applied and ("S1", "e2e") in applied and ("S1", "test") not in applied
    assert "timeout-minutes: 10" in fixed and "timeout-minutes: 68" in fixed
    assert all(check(WF, fixed, applied).values())


def test_single_value_still_works():
    fixed, applied = repair(WF, timeout=15, smells={"S1"})
    assert sorted(loc for s, loc in applied) == ["e2e", "lint", "test"]       # not the reusable-workflow job
    assert fixed.count("timeout-minutes: 15") == 3


def test_cli_job_timeout(tmp_path, capsys):
    p = tmp_path / "ci.yml"
    p.write_text(WF, encoding="utf-8")
    assert main(["--file", str(p), "--repair", "--job-timeout", "e2e=68", "--job-timeout", "lint=10"]) == 0
    out = capsys.readouterr().out
    assert "+    timeout-minutes: 68" in out and "+    timeout-minutes: 10" in out
    assert "S1 (test)" not in out


def test_cli_job_timeout_errors(tmp_path):
    p = tmp_path / "ci.yml"
    p.write_text(WF, encoding="utf-8")
    for bad in (["--job-timeout", "e2e"], ["--job-timeout", "e2e=0"], ["--job-timeout", "=5"],
                ["--job-timeout", "e2e=5", "--timeout", "5"]):
        try:
            main(["--file", str(p), "--repair", *bad])
        except SystemExit as e:
            assert "timeout" in str(e)
        else:
            raise AssertionError(bad)
