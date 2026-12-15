"""WorkflowTrim command line.

Scan a GitHub repository (detect only):
    python -m workflowtrim owner/repo [--json] [--savings [--days 90] [--max-runs 300] [--prices prices.json]]
                           [--pr | --create-pr [--no-draft]]
--savings also estimates the job-minutes and cost that S1 and S2 wasted, per job, from the run history (set
GITHUB_TOKEN: it reads one page per run). With --json the output is then {"findings": [...], "savings": {...}}.

Scan one or more local workflow files, optionally preview the repair (the original is never changed):
    python -m workflowtrim --file ci.yml [--file other.yml] [--dir .github/workflows] [--repair] [--write]
                           [--target-repo owner/name] [--branch main] [--timeout 15 | --job-timeout build=25]
                           [--json] [--sarif out.sarif] [--fail-on finding|any] [-v | -vv]
    python -m workflowtrim [--gitlab .gitlab-ci.yml] [--jenkins Jenkinsfile] [--repair] [--write] [--timeout 30]

--target-repo / --branch / --timeout enable the S5 (fork guard), S6 (push branches) and S1 (timeout, minutes taken from
your own run history) repairs; without them those repairs are not made. --job-timeout JOB=MINUTES (repeatable) sets
the S1 timeout of one job; jobs without a value are left unchanged. --write saves <name>.repaired.yml next to
the original and implies --repair. --dir scans every *.yml / *.yaml file directly in a folder (not its subfolders,
as GitHub does for .github/workflows), except the *.repaired.yml files that --write creates.
--sarif FILE also writes the findings as SARIF 2.1.0 (for GitHub code scanning; paths relative to the current folder,
which should be the repository root). Works with a repository scan too.
--fail-on finding (findings that are not advisory) or any (advisory ones too) makes the command exit with 3 when there
are such findings, so it can fail a CI job; without it, findings do not change the exit code.
--history FILE stores the counts of each scan (and the --savings estimate) in a local SQLite file and prints the
change since the previous scan of the same repository or folder on stderr; --show-history lists the stored scans.
--pr previews a pull request (one commit on a new branch, into the default branch) with the repairs that pass every
safety check; --create-pr opens it as a draft (--no-draft: a normal one). Nothing is ever merged or written to the
default branch. With --savings, S1 is fixed too.
--gitlab FILE and --jenkins FILE scan a .gitlab-ci.yml or Jenkinsfile for the same kinds of waste; --repair / --write
add the safe fixes (lines are only inserted), with --timeout / --job-timeout for S1. Experimental, not part of the
study. --json, --sarif, --fail-on and --history work with them too.
-v shows progress on stderr, -vv also API calls and timings.
Exit code: 0 on success, 1 on usage or input errors (or when the reader of the output stops early, as with | head) (including a local file that is not valid workflow YAML), 2 when
a repair fails one of its safety checks, 3 when --fail-on finds findings. The first of 2, 1, 3 that applies wins.
"""
import argparse
import errno
import json
import logging
import os
import sqlite3
import sys
import time

import requests

from workflowtrim import __version__
from workflowtrim.fetch import fetch_workflows, valid_repo
from workflowtrim.lines import detect_with_lines
from workflowtrim.rules import is_advisory, parse


def _build_parser():
    ap = argparse.ArgumentParser(prog="python -m workflowtrim", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?", help="GitHub repository as owner/name (needs network; GITHUB_TOKEN recommended)")
    ap.add_argument("--file", "-f", action="extend", nargs="+", default=[], metavar="PATH",
                    help="local workflow file(s) (repeatable)")
    ap.add_argument("--dir", "-d", action="append", default=[], metavar="FOLDER",
                    help="scan every *.yml / *.yaml file in a folder, e.g. .github/workflows (repeatable)")
    ap.add_argument("--gitlab", action="extend", nargs="+", default=[], metavar="PATH",
                    help="GitLab CI file(s) to scan or repair (experimental)")
    ap.add_argument("--jenkins", action="extend", nargs="+", default=[], metavar="PATH",
                    help="Jenkinsfile(s) to scan or repair (experimental)")
    ap.add_argument("--json", action="store_true", help="print findings as JSON")
    ap.add_argument("--savings", action="store_true",
                    help="repository scan: estimate wasted job-minutes and cost (S1, S2) from the run history")
    ap.add_argument("--days", type=int, default=90, help="with --savings: history window in days (default 90)")
    ap.add_argument("--max-runs", type=int, default=300, dest="max_runs",
                    help="with --savings: most recent runs to read, one API call each (default 300)")
    ap.add_argument("--prices", metavar="FILE", help="with --savings: JSON file of runner label: USD per minute")
    ap.add_argument("--history", metavar="FILE",
                    help="store the counts of each scan in this SQLite file and show the change since the last one")
    ap.add_argument("--show-history", action="store_true", dest="show_history",
                    help="print the scans stored in --history (of the given repository or folder, else all); no scan")
    ap.add_argument("--pr", action="store_true",
                    help="repository scan: preview a pull request with the repairs that pass every safety check")
    ap.add_argument("--create-pr", action="store_true", dest="create_pr",
                    help="open that pull request (a draft, from a new branch; needs GITHUB_TOKEN, see README)")
    ap.add_argument("--no-draft", action="store_true", dest="no_draft", help="with --create-pr: a normal pull request")
    ap.add_argument("--version", action="version", version=f"workflowtrim {__version__}")
    ap.add_argument("--verbose", "-v", action="count", default=0,
                    help="show progress on stderr (-v); -vv also shows API calls and timings")
    ap.add_argument("--sarif", metavar="FILE", help="also write the findings as SARIF 2.1.0 to FILE")
    ap.add_argument("--fail-on", dest="fail_on", choices=("finding", "any"),
                    help="exit with 3 when there are findings (finding: not advisory; any: advisory ones too)")
    ap.add_argument("--repair", action="store_true", help="preview the automatic repair of local files (diff + checks)")
    ap.add_argument("--write", action="store_true", help="save <name>.repaired.yml next to each repaired local file")
    ap.add_argument("--timeout", type=int, help="minutes for the S1 repair (from your own run history)")
    ap.add_argument("--job-timeout", dest="job_timeout", action="append", default=[], metavar="JOB=MINUTES",
                    help="S1 timeout of one job (repeatable); the per-job alternative to --timeout")
    ap.add_argument("--branch", help="default branch name, enables the S6 repair")
    ap.add_argument("--target-repo", dest="target_repo", metavar="OWNER/NAME",
                    help="repository the local file belongs to, enables the S5 repair")
    return ap


def _read_local(path):
    """Text of a local workflow file; utf-8-sig drops the BOM that PowerShell's `-Encoding UTF8` writes."""
    with open(path, encoding="utf-8-sig") as fh:
        return fh.read()


def _scan(name, text, repo):
    """Findings of one file as dicts; `line` is the 1-based line of the job or trigger key (None if not found)."""
    return [{"repo": repo, "file": name, "smell": s, "location": loc, "message": msg, "advisory": is_advisory(msg),
             "line": line} for s, loc, msg, line in detect_with_lines(text)]


def _unparseable(text):
    """True when the detector cannot analyse the text (YAML syntax error, or the top level is not a mapping).
    `detect` returns no findings for such a file, which must not be reported as a clean file."""
    return parse(text) is None


def _dir_files(folder):
    """Workflow files directly in `folder`, sorted; *.repaired.yml / *.repaired.yaml (written by --write) left out."""
    if not os.path.isdir(folder):
        raise SystemExit(f"'{folder}' is not a folder")
    names = sorted(n for n in os.listdir(folder)
                   if n.lower().endswith((".yml", ".yaml")) and not n.lower().endswith((".repaired.yml", ".repaired.yaml"))
                   and os.path.isfile(os.path.join(folder, n)))
    return [os.path.join(folder, n) for n in names]


def _fails(results, fail_on):
    """True when --fail-on is set and the results contain findings of that kind."""
    if fail_on == "any":
        return bool(results)
    if fail_on == "finding":
        return any(not r["advisory"] for r in results)
    return False


def _write_sarif(path, results, remote):
    """Write the SARIF log; a path that cannot be written ends the command with exit 1."""
    from workflowtrim.sarif import to_sarif
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(to_sarif(results, remote=remote), fh, indent=2)
    except OSError as e:
        raise SystemExit(f"cannot write the SARIF file '{path}': {e}") from e
    print(f"SARIF written: {path} ({len(results)} result(s))", file=sys.stderr)


def _print_findings(results, header):
    print(header + "\n")
    for r in results:
        where = f"{r['file']}:{r['line']}" if r["line"] else r["file"]
        print(f"{r['smell']}  {where:<32} {r['location']:<20} {r['message']}")


def _savings(args, repo, files, results, prices):
    """The run-history estimate of the repository scan (--savings)."""
    from workflowtrim.savings import estimate, s1_job_names
    smells_by_file = {}
    for r in results:
        if not r["advisory"]:                        # deliberate choices are not priced
            smells_by_file.setdefault(r["file"], set()).add(r["smell"])
    names = s1_job_names(files, [(r["file"], r["location"]) for r in results if r["smell"] == "S1"])
    try:
        return estimate(repo, smells_by_file, days=args.days, max_runs=args.max_runs, s1_job_names=names, prices=prices,
                        progress=lambda i, n: log.info("reading jobs of run %d/%d", i, n))
    except requests.RequestException as e:
        raise SystemExit(f"the run history of {repo} could not be read: {e}") from e


def _print_savings(s):
    print(f"\nEstimated waste from {s['runs']} completed runs" + (f" ({s['from']} to {s['to']})" if s["runs"] else "")
          + f": {s['minutes']} job-minutes, ${s['cost_usd']}")
    print(f"  S1 (timeout): {s['S1']['minutes']} min, ${s['S1']['cost_usd']}    "
          f"S2 (cancel superseded PR runs): {s['S2']['minutes']} min, ${s['S2']['cost_usd']}")
    if s["by_job"]:
        print("\n  minutes    cost  runs  job")
        for r in s["by_job"][:15]:
            print(f"  {r['minutes']:>7}  {'$' + format(r['cost_usd'], '.2f'):>6}  {r['runs']:>4}  {r['file']}: {r['job']}")
        if len(s["by_job"]) > 15:
            print(f"  ... and {len(s['by_job']) - 15} more jobs (--json lists all)")
    print("  Only S1 and S2 are estimated. Cost is at list price (standard runners are free for public repositories).")


def _record(args, target, files, results, savings=None):
    """--history: store this scan and say on stderr what changed since the last scan of the same target."""
    from workflowtrim import history
    try:
        row, previous = history.record(args.history, target, files, results, savings)
    except (sqlite3.Error, OSError, ValueError) as e:
        raise SystemExit(f"cannot write the history file '{args.history}': {e}") from e
    print(history.compare(row, previous), file=sys.stderr)


def _show_history(args, target):
    from workflowtrim import history
    if not os.path.isfile(args.history):
        raise SystemExit(f"no history file '{args.history}' (run a scan with --history first)")
    try:
        found = history.rows(args.history, target)
    except (sqlite3.Error, OSError, ValueError) as e:
        raise SystemExit(f"cannot read the history file '{args.history}': {e}") from e
    if args.json:
        print(json.dumps(found, indent=2))
        return 0
    if not found:
        print("no scans stored" + (f" for {target}" if target else ""))
        return 0
    print(f"{'date (UTC)':<20} {'findings':>8} {'advisory':>8} {'minutes':>8} {'cost':>7}  target")
    for r in found:
        minutes = "-" if r["minutes"] is None else r["minutes"]
        cost = "-" if r["cost_usd"] is None else "$" + format(r["cost_usd"], ".2f")
        print(f"{r['at'].replace('T', ' ').rstrip('Z'):<20} {r['findings']:>8} {r['advisory']:>8} {minutes:>8} {cost:>7}  "
              f"{r['target']}")
    return 0


def _pull_request(args, savings):
    """--pr: preview the pull request with the checked repairs; --create-pr: open it (draft unless --no-draft)."""
    from workflowtrim import pr
    from workflowtrim.repair import ActionlintError, diff
    try:
        p = pr.plan(args.repo, savings["job_durations"] if savings else None)
    except ActionlintError as e:
        raise SystemExit(f"cannot check the repairs: {e}. No pull request is proposed.") from e
    except pr.PRError as e:
        raise SystemExit(f"pull request: {e}") from e
    print(f"\nPull request {'' if args.create_pr else 'preview '}for {p.repo} (into {p.default_branch} at {p.base_sha[:7]})")
    for c in p.changes:
        state = "checks OK" if c.ok else "NOT included, failed: " + ", ".join(k for k, v in c.checks.items() if not v)
        print(f"  {c.path}: {', '.join(f'{s} ({loc})' for s, loc in c.applied)}  [{state}]")
    if not args.savings:
        print("  S1 is fixed only with --savings, which takes each job's timeout from its run history.")
    if not p.ready:
        print("  No repair passed every safety check: nothing to propose.")
        return
    if not args.create_pr:
        for c in p.ready:
            print("\n" + diff(c.original, c.fixed, c.path))
        print(f"Title: {pr.title(p)}\n\n{pr.body(p)}\n")
        print("This is a preview: nothing was written. Add --create-pr to open it as a draft pull request "
              "(GITHUB_TOKEN must be allowed to change workflow files, see README).")
        return
    try:
        url = pr.create(p, draft=not args.no_draft)
    except pr.PRError as e:
        raise SystemExit(f"pull request not opened: {e}") from e
    print(f"\n{'Draft pull' if not args.no_draft else 'Pull'} request opened: {url}")


def _run_remote(args):
    repo = args.repo
    if not valid_repo(repo):
        raise SystemExit(f"'{repo}' is not an owner/name repository (letters, digits, '-', '_' and '.' only)")
    prices = None
    if args.prices:                                   # read before any API call
        from workflowtrim.savings import load_prices
        try:
            prices = load_prices(args.prices)
        except (OSError, ValueError) as e:
            raise SystemExit(f"--prices '{args.prices}': {e}") from e
    try:
        files = fetch_workflows(repo)
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else "?"
        hint = " (set GITHUB_TOKEN, see README)" if status in (401, 403) else ""
        raise SystemExit(f"GitHub API error {status} for {repo}{hint}") from e
    except requests.RequestException as e:
        raise SystemExit(f"Network error while contacting the GitHub API: {e}") from e
    if not files:
        print(f"{repo}: no workflow files found")
        if args.sarif:
            _write_sarif(args.sarif, [], remote=True)     # an empty log, so an upload step still finds its file
        return 0
    log.info("%s: fetched %d workflow file(s)", repo, len(files))
    results = [r for name, text in files for r in _scan(name, text, repo)]
    skipped = [name for name, text in files if _unparseable(text)]
    if skipped:
        print(f"Not analysed (not valid workflow YAML): {', '.join(skipped)}", file=sys.stderr)
    savings = _savings(args, repo, files, results, prices) if args.savings else None
    if args.json:
        print(json.dumps({"findings": results, "savings": savings} if args.savings else results, indent=2))
    else:
        _print_findings(results, f"{repo}: {len(files)} workflow file(s), {len(results)} finding(s)")
        if savings:
            _print_savings(savings)
    if args.history:
        _record(args, args.target, len(files) - len(skipped), results, savings)
    if args.pr:
        _pull_request(args, savings)
    if args.sarif:
        _write_sarif(args.sarif, results, remote=True)
    return 3 if _fails(results, args.fail_on) else 0


def _repair_other(args, system, path, text, timeout):
    """--repair / --write of one GitLab or Jenkins file. Returns True when a safety check failed."""
    from workflowtrim import other_repair
    from workflowtrim.repair import diff
    repair_fn, check_fn = ((other_repair.repair_gitlab, other_repair.check_gitlab) if system == "GitLab CI"
                           else (other_repair.repair_jenkins, other_repair.check_jenkins))
    fixed, applied, left = repair_fn(text, timeout=timeout)
    out = sys.stderr if args.json else sys.stdout
    for smell, loc, reason in left:
        print(f"Not repaired: {smell} ({loc}): {reason}", file=out)
    if not applied:
        print("No automatic repair is proposed for this file.\n", file=out)
        return False
    checks = check_fn(text, fixed, applied)
    if not args.json:
        print("\nRepairs:", ", ".join(f"{s} ({loc})" for s, loc in applied))
        print("Checks :", "  ".join(f"{'OK  ' if v else 'FAIL '}{k}" for k, v in checks.items()))
        print("\n" + diff(text, fixed, os.path.basename(path)))
    if not all(checks.values()):
        print("A safety check failed: do NOT use this repair; fix the file by hand.", file=sys.stderr)
        return True
    if args.write:
        root, ext = os.path.splitext(path)
        saved = f"{root}.repaired{ext}" if ext else f"{path}.repaired"
        with open(saved, "w", encoding="utf-8", newline="") as fh:
            fh.write(fixed)
        print(f"Saved: {saved}  (the original file is unchanged)", file=out)
    elif not args.json:
        print("Preview only. Add --write to save the repaired file next to the original.\n")
    print(f"Validate it with the {'GitLab CI Lint' if system == 'GitLab CI' else 'Jenkins declarative linter'} "
          "before use (no offline linter).", file=out)
    return False


def _scan_other(args, results_so_far, timeout=None):
    """--gitlab / --jenkins. Returns (a file could not be analysed, a repair failed a safety check)."""
    from workflowtrim.other_ci import detect_gitlab, detect_jenkins
    bad = failed = False
    for system, detect_fn, paths in (("GitLab CI", detect_gitlab, args.gitlab), ("Jenkins", detect_jenkins, args.jenkins)):
        for path in paths:
            try:
                text = _read_local(path)
            except (OSError, UnicodeDecodeError) as e:
                raise SystemExit(f"cannot read '{path}': {e}") from e
            found = detect_fn(text)
            if found is None:
                bad = True
                print(f"{path}: not analysed: this does not look like a {system} file", file=sys.stderr)
                continue
            results = [{"repo": None, "file": path, "smell": smell, "location": loc, "message": msg,
                        "advisory": is_advisory(msg), "line": line} for smell, loc, msg, line in found]
            results_so_far.extend(results)
            if not args.json:
                _print_findings(results, f"{path}: {len(results)} finding(s)  [{system}, experimental]")
            if args.repair or args.write:
                failed = _repair_other(args, system, path, text, timeout) or failed
    return bad, failed


def _run_local(args):
    from workflowtrim.repair import ActionlintError, check, diff, repair  # imported late: needs ruamel.yaml, actionlint
    failed_checks = False
    input_errors = False
    all_results = []
    if args.target_repo and not valid_repo(args.target_repo):
        raise SystemExit(f"'{args.target_repo}' is not an owner/name repository")
    if args.timeout is not None and args.timeout < 1:
        raise SystemExit("--timeout must be a positive number of minutes")
    timeout = args.timeout
    if args.job_timeout:
        if args.timeout is not None:
            raise SystemExit("give either --timeout or --job-timeout, not both")
        timeout = {}
        for item in args.job_timeout:
            job, sep, minutes = item.partition("=")
            if not sep or not job.strip() or not minutes.strip().isdigit() or int(minutes) < 1:
                raise SystemExit(f"--job-timeout '{item}': use JOB=MINUTES with a positive whole number")
            timeout[job.strip()] = int(minutes)
    for path in args.file:
        try:
            text = _read_local(path)
        except (OSError, UnicodeDecodeError) as e:
            raise SystemExit(f"cannot read '{path}': {e}") from e
        if _unparseable(text):
            input_errors = True
            print(f"{path}: not analysed: the file is not valid workflow YAML (syntax error, or the top level "
                  "is not a mapping). Fix the file and run again.", file=sys.stderr)
            continue
        results = _scan(path, text, args.target_repo)
        all_results.extend(results)
        log.info("%s: %d finding(s), %d advisory", path, len(results), sum(r["advisory"] for r in results))
        if not args.json:
            _print_findings(results, f"{path}: {len(results)} finding(s)")
        if not (args.repair or args.write):
            continue
        fixed, applied = repair(text, repo=args.target_repo, default_branch=args.branch, timeout=timeout)
        log.debug("%s: repairs applied: %s", path, ", ".join(f"{s} ({loc})" for s, loc in applied) or "none")
        if not applied:
            if not args.json:
                print("\nNo automatic repair is proposed for this file.\n")
            continue
        started = time.perf_counter()
        try:
            checks = check(text, fixed, applied)
            log.debug("%s: safety checks took %.2f s", path, time.perf_counter() - started)
        except ActionlintError as e:
            raise SystemExit(f"cannot check the repair of '{path}': {e}. No repair is proposed.") from e
        if not args.json:
            print("\nRepairs:", ", ".join(f"{s} ({loc})" for s, loc in applied))
            print("Checks :", "  ".join(f"{'OK  ' if v else 'FAIL '}{k}" for k, v in checks.items()))
            print("\n" + diff(text, fixed, os.path.basename(path)))
        if not all(checks.values()):
            failed_checks = True
            print("A safety check failed: do NOT use this repair; fix the file by hand.", file=sys.stderr)
            continue
        if args.write:
            root, ext = os.path.splitext(path)
            out = f"{root}.repaired{ext or '.yml'}"
            with open(out, "w", encoding="utf-8", newline="") as fh:
                fh.write(fixed)
            print(f"Saved: {out}  (the original file is unchanged)", file=sys.stderr if args.json else sys.stdout)
        elif not args.json:
            print("Preview only. Add --write to save the repaired file next to the original.\n")
    bad, failed = _scan_other(args, all_results, timeout)
    input_errors, failed_checks = bad or input_errors, failed or failed_checks
    if args.json:
        print(json.dumps(all_results, indent=2))
    if args.history:
        if input_errors:                             # a partial count would look like an improvement
            print("history: not saved, because a file could not be analysed", file=sys.stderr)
        else:
            _record(args, args.target, len(args.file) + len(args.gitlab) + len(args.jenkins), all_results)
    if args.sarif:
        _write_sarif(args.sarif, all_results, remote=False)
    if failed_checks:
        return 2
    if input_errors:
        return 1
    return 3 if _fails(all_results, args.fail_on) else 0


log = logging.getLogger("workflowtrim")


class _StderrHandler(logging.StreamHandler):
    """Writes to whatever sys.stderr is at the time of the message (not the one at setup)."""

    @property
    def stream(self):
        return sys.stderr

    @stream.setter
    def stream(self, value):
        pass


def _setup_logging(verbosity):
    """-v: progress messages (INFO); -vv: also details such as API calls and timings (DEBUG). On stderr, so they
    never mix with findings or JSON on stdout. Default: warnings only."""
    level = logging.WARNING if not verbosity else (logging.INFO if verbosity == 1 else logging.DEBUG)
    for h in [h for h in log.handlers if getattr(h, "_workflowtrim", False)]:
        log.removeHandler(h)
    handler = _StderrHandler()
    handler.setFormatter(logging.Formatter("workflowtrim %(levelname)s: %(message)s"))
    handler._workflowtrim = True
    log.addHandler(handler)
    log.setLevel(level)
    log.propagate = False


class _Stdout:
    """Stands in for sys.stdout while the command runs: a write or flush that fails because the reader of a pipe
    has stopped (`| head`, `| more`) becomes BrokenPipeError. On Windows that failure shows as OSError EINVAL rather
    than BrokenPipeError; wrapping stdout itself means only errors of stdout are read that way, never others (for
    example an invalid --write path)."""

    def __init__(self, stream):
        self._stream = stream

    def _guard(self, fn, *a):
        try:
            return fn(*a)
        except BrokenPipeError:
            raise
        except OSError as e:
            if e.errno in (errno.EPIPE, errno.EINVAL):
                raise BrokenPipeError(errno.EPIPE, "the reader of the output has stopped") from e
            raise

    def write(self, text):
        return self._guard(self._stream.write, text)

    def flush(self):
        return self._guard(self._stream.flush)

    def __getattr__(self, name):
        return getattr(self._stream, name)


def main(argv=None):
    """Command-line entry point (also the `workflowtrim` console script). When the reader of the output stops early
    (`workflowtrim ... | head`), the command ends quietly with exit 1 instead of a traceback."""
    real = sys.stdout
    if hasattr(real, "reconfigure"):                      # the Windows console is often cp1252
        real.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout = _Stdout(real)
    try:
        code = _main(argv)
        sys.stdout.flush()
        return code
    except BrokenPipeError:
        try:                                              # stop Python's own flush at exit from failing again
            os.dup2(os.open(os.devnull, os.O_WRONLY), real.fileno())
        except (OSError, ValueError, AttributeError):     # no real file descriptor (e.g. captured output in tests)
            pass
        return 1
    finally:
        sys.stdout = real


def _main(argv=None):
    ap = _build_parser()
    args = ap.parse_args(argv)
    _setup_logging(args.verbose)
    if args.repo and (args.file or args.dir or args.gitlab or args.jenkins):
        ap.error("give either a GitHub repository or --file / --dir / --gitlab / --jenkins, not both")
    if args.savings and not args.repo:
        ap.error("--savings needs a GitHub repository (owner/name): it reads the run history")
    if args.prices and not args.savings:
        ap.error("--prices is used with --savings")
    if args.days < 1 or args.max_runs < 1:
        ap.error("--days and --max-runs must be positive")
    if args.create_pr:
        args.pr = True
    if args.pr and not args.repo:
        ap.error("--pr / --create-pr need a GitHub repository (owner/name); for local files use --repair / --write")
    if args.pr and args.json:
        ap.error("--pr / --create-pr print a preview or a link, not JSON")
    if args.no_draft and not args.create_pr:
        ap.error("--no-draft is used with --create-pr")
    if args.create_pr and not os.environ.get("GITHUB_TOKEN"):
        ap.error("--create-pr needs GITHUB_TOKEN (a token that may change workflow files, see README)")
    if args.show_history and not args.history:
        ap.error("--show-history needs --history FILE")
    # the name under which scans are stored: the repository, else the folders (or files) as absolute paths
    args.target = args.repo or ";".join(sorted(os.path.abspath(p) for p in (args.dir or args.file) + args.gitlab + args.jenkins)) or None
    if args.show_history:
        return _show_history(args, args.target)
    if args.dir:
        found = [f for d in args.dir for f in _dir_files(d)]
        log.info("--dir: %d workflow file(s) in %s", len(found), ", ".join(args.dir))
        if not found:
            raise SystemExit(f"no *.yml / *.yaml workflow file in {', '.join(args.dir)}")
        args.file = args.file + [f for f in found if f not in args.file]
    if not args.repo and not args.file and not args.gitlab and not args.jenkins:
        print(__doc__)
        return 1
    if args.repo and (args.repair or args.write):
        ap.error("--repair / --write work on local files (--file / --dir); the repository scan is detect-only")
    return _run_remote(args) if args.repo else _run_local(args)


if __name__ == "__main__":
    sys.exit(main())
