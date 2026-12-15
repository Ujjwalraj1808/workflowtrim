"""WorkflowTrim command line.

Scan a GitHub repository (detect only):
    python -m workflowtrim owner/repo [--json]

Scan one or more local workflow files, optionally preview the repair (the original is never changed):
    python -m workflowtrim --file ci.yml [--file other.yml] [--dir .github/workflows] [--repair] [--write]
                           [--target-repo owner/name] [--branch main] [--timeout 15 | --job-timeout build=25]
                           [--json] [--sarif out.sarif] [--fail-on finding|any]

--target-repo / --branch / --timeout enable the S5 (fork guard), S6 (push branches) and S1 (timeout, minutes taken from
your own run history) repairs; without them those repairs are not made. --job-timeout JOB=MINUTES (repeatable) sets
the S1 timeout of one job; jobs without a value are left unchanged. --write saves <name>.repaired.yml next to
the original and implies --repair. --dir scans every *.yml / *.yaml file directly in a folder (not its subfolders,
as GitHub does for .github/workflows), except the *.repaired.yml files that --write creates.
--sarif FILE also writes the findings as SARIF 2.1.0 (for GitHub code scanning; paths relative to the current folder,
which should be the repository root). Works with a repository scan too.
--fail-on finding (findings that are not advisory) or any (advisory ones too) makes the command exit with 3 when there
are such findings, so it can fail a CI job; without it, findings do not change the exit code.
Exit code: 0 on success, 1 on usage or input errors (including a local file that is not valid workflow YAML), 2 when
a repair fails one of its safety checks, 3 when --fail-on finds findings. The first of 2, 1, 3 that applies wins.
"""
import argparse
import json
import os
import sys

import requests

from workflowtrim.fetch import fetch_workflows, valid_repo
from workflowtrim.lines import detect_with_lines
from workflowtrim.rules import is_advisory, parse


def _build_parser():
    ap = argparse.ArgumentParser(prog="python -m workflowtrim", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?", help="GitHub repository as owner/name (needs network; GITHUB_TOKEN recommended)")
    ap.add_argument("--file", "-f", action="append", default=[], metavar="PATH", help="local workflow file (repeatable)")
    ap.add_argument("--dir", "-d", action="append", default=[], metavar="FOLDER",
                    help="scan every *.yml / *.yaml file in a folder, e.g. .github/workflows (repeatable)")
    ap.add_argument("--json", action="store_true", help="print findings as JSON")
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


def _run_remote(args):
    repo = args.repo
    if not valid_repo(repo):
        raise SystemExit(f"'{repo}' is not an owner/name repository (letters, digits, '-', '_' and '.' only)")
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
    results = [r for name, text in files for r in _scan(name, text, repo)]
    skipped = [name for name, text in files if _unparseable(text)]
    if skipped:
        print(f"Not analysed (not valid workflow YAML): {', '.join(skipped)}", file=sys.stderr)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        _print_findings(results, f"{repo}: {len(files)} workflow file(s), {len(results)} finding(s)")
    if args.sarif:
        _write_sarif(args.sarif, results, remote=True)
    return 3 if _fails(results, args.fail_on) else 0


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
        if not args.json:
            _print_findings(results, f"{path}: {len(results)} finding(s)")
        if not (args.repair or args.write):
            continue
        fixed, applied = repair(text, repo=args.target_repo, default_branch=args.branch, timeout=timeout)
        if not applied:
            if not args.json:
                print("\nNo automatic repair is proposed for this file.\n")
            continue
        try:
            checks = check(text, fixed, applied)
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
    if args.json:
        print(json.dumps(all_results, indent=2))
    if args.sarif:
        _write_sarif(args.sarif, all_results, remote=False)
    if failed_checks:
        return 2
    if input_errors:
        return 1
    return 3 if _fails(all_results, args.fail_on) else 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):                 # the Windows console is often cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = _build_parser()
    args = ap.parse_args(argv)
    if args.repo and (args.file or args.dir):
        ap.error("give either a GitHub repository or --file / --dir, not both")
    if args.dir:
        found = [f for d in args.dir for f in _dir_files(d)]
        if not found:
            raise SystemExit(f"no *.yml / *.yaml workflow file in {', '.join(args.dir)}")
        args.file = args.file + [f for f in found if f not in args.file]
    if not args.repo and not args.file:
        print(__doc__)
        return 1
    if args.repo and (args.repair or args.write):
        ap.error("--repair / --write work on local files (--file / --dir); the repository scan is detect-only")
    return _run_remote(args) if args.repo else _run_local(args)


if __name__ == "__main__":
    sys.exit(main())
