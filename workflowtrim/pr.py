"""Open a pull request with the repairs of a repository's workflows (v1.4).

plan() reads the workflow files at the current commit of the default branch, repairs them and runs the safety
checks; nothing is written. create() then writes only to a new branch: one commit with every file whose repair
passed all checks, and a draft pull request into the default branch. The default branch is never changed and
nothing is merged.

The token (GITHUB_TOKEN) must be allowed to push to the repository and to change workflow files: the `repo` and
`workflow` scopes of a classic token, or Contents, Pull requests and Workflows "Read and write" of a fine-grained
token. The GITHUB_TOKEN of a GitHub Actions run can never change workflow files."""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from .fetch import API, _headers
from .repair import check, repair
from .sarif import SMELLS
from .savings import job_timeouts

log = logging.getLogger("workflowtrim")

BRANCH_PREFIX = "workflowtrim/"
WORKFLOW_DIR = ".github/workflows"
WHAT_THE_FIX_DOES = {
    "S1": "adds `timeout-minutes`, taken from the job's own run history (1.5 × P95 of its successful runs)",
    "S2": "cancels superseded pull-request runs (`concurrency` with `cancel-in-progress` for pull requests only)",
    "S3": "adds the `cache:` input of the setup action that matches the install command",
    "S5": "skips scheduled runs in forks (`if:` on the repository name)",
    "S6": "runs `push` only on the default branch, so a pull request does not start the workflow twice",
    "S8": "keeps uploaded artifacts for 7 days instead of 90",
}


class PRError(Exception):
    """The pull request cannot be prepared or opened; the message says why."""


def _hint(status, message):
    text = message.lower()
    if status == 401:
        return " The token is not valid (check GITHUB_TOKEN)."
    if "workflow" in text and ("scope" in text or "permission" in text or "refusing" in text):
        return (" The token may not change workflow files: give it the `workflow` scope (classic token) or "
                "Workflows: Read and write (fine-grained token).")
    if status in (403, 404):
        return (" The token may lack access: it needs Contents, Pull requests and Workflows: Read and write "
                "(fine-grained) or the `repo` and `workflow` scopes (classic).")
    if "draft" in text:
        return " This repository does not allow draft pull requests: run again with --no-draft."
    return ""


class GitHub:
    """The few REST calls the pull request needs, for one repository. Errors become PRError; the token is sent
    in the Authorization header only and never appears in a message."""

    def __init__(self, repo):
        self.repo = repo

    def request(self, method, path, json=None, params=None, raw=False, missing_ok=False):
        headers = _headers()
        if raw:
            headers["Accept"] = "application/vnd.github.raw"
        url = f"{API}/repos/{self.repo}{path}"
        try:
            r = requests.request(method, url, headers=headers, json=json, params=params, timeout=30)
        except requests.RequestException as e:
            raise PRError(f"network error while calling GitHub ({method} {path or '/'}): {e}") from e
        log.debug("%s %s -> %s", method, url, r.status_code)
        if r.status_code == 404 and missing_ok:
            return None
        if r.status_code >= 400:
            try:
                message = r.json().get("message", "")
            except ValueError:
                message = r.text[:200]
            if r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0":
                raise PRError("GitHub API rate limit reached; set GITHUB_TOKEN or wait an hour")
            raise PRError(f"GitHub refused {method} {path or '/'} ({r.status_code}: {message}).{_hint(r.status_code, message)}")
        if raw:
            return r.text
        return r.json() if r.content else None


@dataclass
class Change:
    path: str
    original: str
    fixed: str
    applied: list
    checks: dict

    @property
    def ok(self):
        return all(self.checks.values())


@dataclass
class Plan:
    repo: str
    default_branch: str
    base_sha: str
    can_push: bool
    archived: bool
    changes: list = field(default_factory=list)

    @property
    def ready(self):
        """The changes that passed every safety check: the only ones that go into the pull request."""
        return [c for c in self.changes if c.ok]


def plan(repo, durations=None, client=None):
    """Read, repair and check the workflow files at the current commit of the default branch.
    durations: savings["job_durations"] (S1 is repaired only for jobs with enough run history); no writes."""
    gh = client or GitHub(repo)
    info = gh.request("GET", "")
    branch = info["default_branch"]
    base = gh.request("GET", f"/git/ref/heads/{quote(branch, safe='/')}")["object"]["sha"]
    out = Plan(repo, branch, base, bool((info.get("permissions") or {}).get("push")), bool(info.get("archived")))
    listing = gh.request("GET", f"/contents/{WORKFLOW_DIR}", params={"ref": base}, missing_ok=True)
    for item in listing if isinstance(listing, list) else []:
        if item.get("type") != "file" or not item["name"].endswith((".yml", ".yaml")):
            continue
        # read at the same commit the new branch starts from, so the pull request changes exactly what was checked
        text = gh.request("GET", f"/contents/{quote(item['path'])}", params={"ref": base}, raw=True)
        timeouts = job_timeouts(text, (durations or {}).get(item["name"], {}))
        fixed, applied = repair(text, repo=repo, default_branch=branch, timeout=timeouts or None)
        if applied:
            out.changes.append(Change(item["path"], text, fixed, applied, check(text, fixed, applied)))
    return out


def _fix_list(applied):
    return "; ".join(f"{s} {SMELLS[s][0]} ({loc})" for s, loc in applied)


def title(p):
    smells = sorted({s for c in p.ready for s, _ in c.applied})
    return f"Fix resource-waste smells in GitHub Actions workflows ({', '.join(smells)})"


def body(p):
    lines = ["WorkflowTrim found resource-waste smells in this repository's GitHub Actions workflows and proposes "
             "these fixes.", "", "| File | Fixes |", "|---|---|"]
    lines += [f"| `{c.path}` | {_fix_list(c.applied)} |" for c in p.ready]
    smells = sorted({s for c in p.ready for s, _ in c.applied})
    lines += ["", "What the fixes do:"] + [f"- **{s}** {WHAT_THE_FIX_DOES[s]}." for s in smells]
    lines += ["", "Every changed file passed WorkflowTrim's safety checks: it parses, the fixed smells are gone, the "
              "jobs and steps are unchanged, and actionlint reports no new error."]
    skipped = [c for c in p.changes if not c.ok]
    if skipped:
        lines += ["", "Not included, because a safety check failed (fix these by hand): "
                  + ", ".join(f"`{c.path}`" for c in skipped) + "."]
    lines += ["", "S4 (path filters) and S7 (full clone) are never changed automatically: they need a person's "
              "decision. Please review the diff before merging; WorkflowTrim does not merge."]
    return "\n".join(lines)


def open_prs(p, client=None):
    """Open pull requests of this repository from an earlier WorkflowTrim branch (html_url list)."""
    gh = client or GitHub(p.repo)
    pulls = gh.request("GET", "/pulls", params={"state": "open", "per_page": 100}) or []
    return [pr["html_url"] for pr in pulls
            if pr["head"]["ref"].startswith(BRANCH_PREFIX) and (pr["head"].get("repo") or {}).get("full_name") == p.repo]


def create(p, client=None, draft=True, now=None):
    """Open the pull request: new branch, one commit with the checked repairs, pull request into the default
    branch. Returns its URL. The branch is deleted again when the pull request cannot be opened."""
    gh = client or GitHub(p.repo)
    if not p.ready:
        raise PRError("there is no repair that passed every safety check, so no pull request is opened")
    if p.archived:
        raise PRError(f"{p.repo} is archived (read-only)")
    if not p.can_push:
        raise PRError(f"the token cannot push to {p.repo}: a pull request is opened from a branch of the same "
                      "repository, so the token needs write access to it")
    existing = open_prs(p, gh)
    if existing:
        raise PRError(f"a WorkflowTrim pull request is already open ({existing[0]}); merge or close it first")
    branch = BRANCH_PREFIX + "fix-" + (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S")
    if branch == p.default_branch:                  # cannot happen with the prefix; never write to the default branch
        raise PRError("refusing to write to the default branch")
    tree = gh.request("POST", "/git/trees", json={
        "base_tree": p.base_sha,
        "tree": [{"path": c.path, "mode": "100644", "type": "blob", "content": c.fixed} for c in p.ready]})
    message = "Fix resource-waste smells in GitHub Actions workflows\n\nFixed by WorkflowTrim:\n" + "\n".join(
        f"- {c.path}: {', '.join(s for s, _ in c.applied)}" for c in p.ready)
    commit = gh.request("POST", "/git/commits", json={"message": message, "tree": tree["sha"], "parents": [p.base_sha]})
    gh.request("POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
    try:
        pr = gh.request("POST", "/pulls", json={"title": title(p), "body": body(p), "head": branch,
                                                "base": p.default_branch, "draft": draft})
    except PRError:
        try:
            gh.request("DELETE", f"/git/refs/heads/{quote(branch, safe='/')}")
        except PRError as cleanup:
            log.warning("could not delete the branch %s again: %s", branch, cleanup)
        raise
    return pr["html_url"]
