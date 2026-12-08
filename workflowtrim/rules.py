"""Resource-waste smell rules. Each rule takes a parsed workflow dict and returns a list of findings.

Detector rules v0.6 (v0.4 produced all published RQ1-RQ4 results; v0.6 = v0.5 plus the S7 string-value fix
and malformed-YAML robustness, see CHANGELOG.md). Changes against v0.4, each with its
evidence in rq2/ and rq3/ (see CHANGELOG.md):
  S2  an explicit `cancel-in-progress: false` is still reported, but as an *advisory* finding because it is
      a deliberate developer decision (the repair keeps it).
  S3  a setup action is reported only when the same job runs an install/build command that the cache would
      speed up; `actions/setup-go` v4+ (default caching, also assumed for SHA pins whose version is unknown),
      an explicit `cache:` input (even `false`), `package-manager-cache: false` and a Gradle action that
      already caches are treated as decisions or as already cached.
  S4  reported as a finding only when the workflow does code work (build/test/lint commands) and is not a
      release/deploy/security-scan/housekeeping workflow; otherwise it is dropped (clear exempt signal) or
      reported as an *advisory* finding (purpose unclear). A `push` trigger limited to tags is not S4.
  S6  `push` limited to tags (`tags` / `tags-ignore`) does not duplicate pull_request runs (the annotation
      protocol already excluded it); `branches-ignore` alone still duplicates runs and is still reported.
  S8  an explicit `retention-days` above 30 is reported as an *advisory* finding (kept by the repair).
Advisory findings keep their smell id and location; their message starts with ADVISORY.
"""
import re

import yaml

RULES_VERSION = "0.6"
ADVISORY = "advisory: "

SETUP_ACTIONS = ("actions/setup-node", "actions/setup-python", "actions/setup-java", "actions/setup-go")
INSTALL_CMDS = ("npm ci", "npm install", "yarn install", "pip install", "mvn ", "gradle", "go build", "go test")
GRADLE_CACHE_ACTIONS = ("gradle/gradle-build-action", "gradle/actions/setup-gradle")

# commands for which the cache of the matching setup action helps
SETUP_INSTALL = {
    "actions/setup-node": re.compile(r"\b(npm\s+(ci|install|i)\b|yarn\b|pnpm\s+(i|install)\b|bun\s+install\b)"),
    "actions/setup-python": re.compile(r"\b(pip3?\s+install|python3?\s+-m\s+pip\s+install|poetry\s+install|"
                                       r"pipenv\s+(install|sync)|uv\s+(sync|pip\s+install))\b"),
    "actions/setup-java": re.compile(r"(^|[\s/])(mvnw?|gradlew?)\b"),
    "actions/setup-go": re.compile(r"\bgo\s+(build|test|vet|install|run|mod|generate|get)\b"),
}

# S4: what the workflow does
CODE_WORK = re.compile(
    r"\b(pytest|py\.test|tox|nox|unittest|jest|vitest|mocha|eslint|prettier|ruff|flake8|pylint|mypy|tsc|"
    r"cargo\s+(build|test|clippy|check)|go\s+(build|test|vet)|mvnw?|gradlew?|make|cmake|ctest|"
    r"dotnet\s+(build|test)|npm\s+(run|test|ci|install)|yarn|pnpm|bazel|rspec|rake|phpunit|"
    r"swift\s+(build|test)|xcodebuild|golangci-lint|npx)\b")
EXEMPT_NAME = re.compile(r"release|publish|deploy|pages|nightly|clean[- ]?up|labeler|stale|triage|housekeep|"
                         r"codeql|scorecard|security|scan|trivy|zizmor|dependabot|dependency[- ]review|"
                         r"commit[- ]?lint|semantic[- ]pr|changelog|backport|checkbox", re.I)
EXEMPT_USES = ("github/codeql-action", "ossf/scorecard-action", "aquasecurity/trivy-action", "zizmorcore/zizmor",
               "actions/dependency-review-action", "gitleaks/", "actions/labeler", "actions/stale",
               "softprops/action-gh-release", "actions/deploy-pages", "actions/configure-pages",
               "pypa/gh-action-pypi-publish", "peaceiris/actions-gh-pages", "actions/first-interaction",
               "amannn/action-semantic-pull-request", "wagoid/commitlint-github-action", "release-drafter/",
               "googleapis/release-please-action", "changesets/action", "cycjimmy/semantic-release-action",
               "ossf/", "anchore/", "snyk/", "shiftleftsecurity/")
EXEMPT_RUN = re.compile(r"\b(npm\s+publish|twine\s+upload|gh\s+release|docker\s+push|helm\s+push|"
                        r"terraform\s+apply|cargo\s+publish|mvnw?\s+.*\bdeploy\b|vsce\s+publish|kubectl\s+apply)\b")


def is_advisory(message):
    """True for findings whose rule cannot decide from the file alone (reported separately from findings)."""
    return str(message).startswith(ADVISORY)


def parse(text):
    try:
        wf = yaml.safe_load(text)
    except yaml.YAMLError:
        return None  # malformed YAML (e.g. tab characters) -> skip this file
    if not isinstance(wf, dict):
        return None
    # PyYAML (YAML 1.1) parses the bare key `on:` as boolean True
    if True in wf:
        wf["on"] = wf.pop(True)
    wf["on"] = _normalize_triggers(wf.get("on"))
    return wf


def _normalize_triggers(on):
    """Return triggers as {event_name: config_dict_or_None}."""
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {e: None for e in on if isinstance(e, str)}   # v1.3 final: non-string entries no longer crash
    if isinstance(on, dict):
        return dict(on)
    return {}                    # missing, null, number or other malformed shape: no triggers to analyse


def _jobs(wf):
    jobs = wf.get("jobs")
    if not isinstance(jobs, dict):
        return {}                # `jobs:` missing, empty or a list: nothing to analyse (v0.6: was a crash)
    # reusable-workflow calls (job has `uses:`) have no steps/timeout of their own
    return {name: job for name, job in jobs.items() if isinstance(job, dict) and "uses" not in job}


def _steps(job):
    return [s for s in (job.get("steps") or []) if isinstance(s, dict)]


def _with(step):
    """The `with:` mapping of a step; {} when it is missing or not a mapping (v0.6: was a crash)."""
    w = step.get("with")
    return w if isinstance(w, dict) else {}


def _uses(step, prefix):
    return str(step.get("uses", "")).startswith(prefix)


def _commands(steps):
    """Shell commands of the `run` steps, comment lines dropped."""
    lines = "\n".join(str(s.get("run", "")) for s in steps).splitlines()
    return "\n".join(l for l in lines if not l.lstrip().startswith("#"))


def s1_missing_timeout(wf):
    return [("S1", job, "no timeout-minutes (default 360 min)")
            for job, cfg in _jobs(wf).items() if "timeout-minutes" not in cfg]


def cancels(concurrency):
    """True if the concurrency block cancels superseded runs: `true`, or an expression such as
    ${{ github.event_name == 'pull_request' }} (the S2 repair writes that one)."""
    if not isinstance(concurrency, dict):
        return False
    c = concurrency.get("cancel-in-progress")
    return c is True or (isinstance(c, str) and "${{" in c)


def explicit_no_cancel(concurrency):
    """True when the developers wrote `cancel-in-progress: false`: a deliberate decision to let runs finish."""
    if not isinstance(concurrency, dict) or "cancel-in-progress" not in concurrency:
        return False
    c = concurrency["cancel-in-progress"]
    return c is False or (isinstance(c, str) and c.strip().lower() == "false")


def s2_no_concurrency_cancel(wf):
    # pull_request only: cancelling superseded push runs can stop deploy/release runs
    if "pull_request" not in wf["on"]:
        return []
    if cancels(wf.get("concurrency")):
        return []
    if all(cancels(cfg.get("concurrency")) for cfg in _jobs(wf).values()) and _jobs(wf):
        return []
    if explicit_no_cancel(wf.get("concurrency")) or any(explicit_no_cancel(cfg.get("concurrency")) for cfg in _jobs(wf).values()):
        return [("S2", "workflow", ADVISORY + "superseded pull_request runs are not cancelled "
                                              "(cancel-in-progress is explicitly false: a deliberate choice)")]
    return [("S2", "workflow", "superseded pull_request runs are not cancelled (no cancel-in-progress)")]


def setup_go_caches_by_default(uses):
    """actions/setup-go caches by default from v4. A commit-SHA pin or a branch gives no version: assume modern."""
    ref = str(uses).split("@", 1)[1] if "@" in str(uses) else ""
    m = re.match(r"v?(\d+)", ref)
    if not m or re.fullmatch(r"[0-9a-f]{40}", ref):
        return True
    return int(m.group(1)) >= 4


def s3_missing_cache(wf):
    out = []
    for job, cfg in _jobs(wf).items():
        steps = _steps(cfg)
        has_cache = any(_uses(s, "actions/cache") or
                        (_uses(s, SETUP_ACTIONS) and _with(s).get("cache"))
                        for s in steps)
        if has_cache:
            continue
        commands = _commands(steps)
        gradle_cached = any(_uses(s, GRADLE_CACHE_ACTIONS) for s in steps)
        has_setup = any(_uses(s, SETUP_ACTIONS) for s in steps)
        for s in steps:
            if _uses(s, SETUP_ACTIONS):
                action = next(a for a in SETUP_ACTIONS if _uses(s, a))
                with_ = _with(s)
                if "cache" in with_ or str(with_.get("package-manager-cache", "")).lower() == "false":
                    continue          # the developers decided (e.g. cache: false)
                if action == "actions/setup-go" and setup_go_caches_by_default(s["uses"]):
                    continue          # caches by default
                if action == "actions/setup-java" and gradle_cached and not re.search(r"(^|[\s/])mvnw?\b", commands):
                    continue          # a Gradle action already caches
                if not SETUP_INSTALL[action].search(commands):
                    continue          # nothing to cache: the job installs or builds nothing
                out.append(("S3", job, f"{s['uses']} without cache input"))
                break
            if not has_setup and not s.get("uses") and any(c in str(s.get("run", "")) for c in INSTALL_CMDS):
                out.append(("S3", job, "dependency install step without actions/cache"))
                break
    return out


def _s4_purpose(wf):
    """'exempt' (release, deploy, security scan, housekeeping), 'code' (build/test/lint work) or 'unclear'."""
    names = [str(wf.get("name", ""))] + [str(j) for j in (wf.get("jobs") or {})]
    jobs = _jobs(wf)
    steps = [s for cfg in jobs.values() for s in _steps(cfg)]
    names += [str(cfg.get("name", "")) for cfg in jobs.values()]
    commands = _commands(steps)
    if any(EXEMPT_NAME.search(n) for n in names if n) \
            or any(str(s.get("uses", "")).lower().startswith(EXEMPT_USES) for s in steps) \
            or EXEMPT_RUN.search(commands):
        return "exempt"
    if CODE_WORK.search(commands):
        return "code"
    return "unclear"


def s4_no_path_filter(wf):
    out = []
    purpose = None
    for ev in ("push", "pull_request"):
        if ev in wf["on"]:
            cfg = wf["on"][ev] or {}
            if "paths" in cfg or "paths-ignore" in cfg:
                continue
            if ev == "push" and ("tags" in cfg or "tags-ignore" in cfg) and "branches" not in cfg:
                continue          # release-style trigger: runs on tags, not on every change
            if purpose is None:
                purpose = _s4_purpose(wf)
            if purpose == "exempt":
                continue
            msg = "no paths / paths-ignore filter"
            if purpose == "unclear":
                msg = ADVISORY + msg + " (the purpose of the workflow is unclear from the file)"
            out.append(("S4", f"on.{ev}", msg))
    return out


def s5_unguarded_fork_run(wf):
    if "schedule" not in wf["on"]:
        return []
    jobs = _jobs(wf)
    guarded = any("github.repository" in str(cfg.get("if", "")) for cfg in jobs.values())
    if guarded or not jobs:
        return []
    return [("S5", "workflow", "scheduled jobs without `if: github.repository == ...` guard "
                               "(run on forks that enable scheduled workflows)")]


def s6_duplicate_triggers(wf):
    on = wf["on"]
    if "push" in on and "pull_request" in on:
        push = on["push"] or {}
        if "branches" in push:
            return []
        if ("tags" in push or "tags-ignore" in push):
            return []             # push runs only for tags: no duplicate of the pull_request run
        return [("S6", "on.push", "push has no branches filter while pull_request is also enabled")]
    return []


def s7_full_clone(wf):
    out = []
    for job, cfg in _jobs(wf).items():
        for s in _steps(cfg):
            if _uses(s, "actions/checkout") and str(_with(s).get("fetch-depth")).strip() == "0":
                out.append(("S7", job, "actions/checkout with fetch-depth: 0 (full clone)"))
    return out


def s8_artifact_retention(wf):
    out = []
    for job, cfg in _jobs(wf).items():
        for s in _steps(cfg):
            if _uses(s, "actions/upload-artifact"):
                days = _with(s).get("retention-days")
                if days is None:
                    out.append(("S8", job, "upload-artifact without retention-days (default 90)"))
                    continue
                try:
                    days = int(days)
                except (TypeError, ValueError):
                    continue  # expression like ${{ ... }} -> cannot judge, skip
                if days > 30:
                    out.append(("S8", job, ADVISORY + f"upload-artifact retention-days={days} (>30, explicit)"))
    return out


RULES = [s1_missing_timeout, s2_no_concurrency_cancel, s3_missing_cache, s4_no_path_filter,
         s5_unguarded_fork_run, s6_duplicate_triggers, s7_full_clone, s8_artifact_retention]


def detect(text):
    """Run all rules on one workflow file. Returns list of (smell_id, location, message)."""
    wf = parse(text)
    if wf is None:
        return []
    findings = []
    for rule in RULES:
        findings.extend(rule(wf))
    return findings
