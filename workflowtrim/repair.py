"""Repair resource-waste smells in a GitHub Actions workflow file.

repair(text) returns (fixed_text, applied) where applied is a list of (smell_id, location).
Edits are made with ruamel.yaml round-trip mode so comments and key order survive.
Detect-only smells:
  S4 (path filter): a workflow skipped by paths-ignore leaves its required checks "Pending",
     which blocks pull requests from merging (GitHub docs, "Troubleshooting required status checks").
  S7 (full clone): removing fetch-depth: 0 can break tools that need history.
S1 is repaired only when a timeout derived from the repository's run history is given
(savings.timeouts_from_runs); without run history there is no safe value.
Repairs that cannot be made safely from the workflow file alone are skipped and the smell stays
reported: S3 when the job's install command does not show which cache fits, or `cache:` is set
explicitly; S6 when `push` already has a branches-ignore / tags / tags-ignore filter; S8 when
`retention-days` is set explicitly (the developers chose that period).
v0.12 (auditor findings, Dec 2026): S2 is skipped when an existing concurrency group is shared by all pull
requests (no ref / PR number in it); S3 is skipped when no checkout before the setup action provides the lock
file, or when the job redirects the package manager's cache directory itself; S5 also guards jobs that have
their own `if:` (combined with it); CRLF files keep their line endings.
"""
import difflib
import functools
import io
import json
import os
import posixpath
import re
import shutil
import subprocess  # nosec B404
import sys

import yaml as pyyaml
from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.util import load_yaml_guess_indent

from workflowtrim.fetch import valid_repo
from workflowtrim.rules import SETUP_ACTIONS, cancels, detect, explicit_no_cancel
from workflowtrim.wfmodel import GRADLE_CACHE_ACTIONS, run_commands  # noqa: F401  (rq3_repair.py imports both from here)
from workflowtrim.wfmodel import jobs as _jobs
from workflowtrim.wfmodel import steps as _steps

RETENTION_DAYS = 7
CANCEL_PR_ONLY = "${{ github.event_name == 'pull_request' }}"
# pull_request runs share a group per PR; every other run gets its own group, so push runs are
# neither serialized nor replaced while pending (GitHub cancels a pending run in the same group).
CONCURRENCY_GROUP = "${{ github.workflow }}-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}"
PIP_REQUIREMENTS = re.compile(r"pip3? install[^\n]*?(?:-r|--requirement)[ =]+([^\s;&|]+)")


def _norm_dir(d):
    """Repository-relative directory ('' = root), or None when it is not a literal path."""
    d = str(d or "").strip().strip("'\"")
    if not d:
        return ""
    if "$" in d or d.startswith(("/", "~")):
        return None
    d = posixpath.normpath(d)
    return "" if d == "." else (None if d.startswith("..") else d)


def run_lines(wf, job, steps):
    """(directory, command) for every shell command of a job's `run` steps, comment lines dropped.
    The directory comes from `working-directory` (step, then job and workflow `defaults.run`) and
    from `cd <dir>` commands earlier in the same script; None when it is not a literal path
    (an expression such as ${{ matrix.dir }} or a shell variable). `(cd x && ...)` is local to its line."""
    def default(obj):
        d = obj.get("defaults") if isinstance(obj, dict) else None
        r = d.get("run") if isinstance(d, dict) else None
        return r.get("working-directory") if isinstance(r, dict) else None
    base = default(job) or default(wf)
    out = []
    for s in steps:
        if "run" not in s:
            continue
        cur = _norm_dir(s.get("working-directory") or base)
        for line in str(s.get("run", "")).splitlines():
            if line.lstrip().startswith("#"):
                continue
            local = line.lstrip().startswith("(")
            here = cur
            for seg in re.split(r"&&|;|\|\|", line.strip().lstrip("(").rstrip(")")):
                seg = seg.strip()
                m = re.fullmatch(r"cd\s+(\S+)", seg)
                if m:
                    target = _norm_dir(m.group(1))
                    here = None if here is None or target is None else _norm_dir(posixpath.join(here, target) if here else target)
                elif seg:
                    out.append((here, seg))
            if not local:
                cur = here
    return out


def _yaml(text):
    """Round-trip loader that keeps quotes and the file's own indentation style."""
    _, _, bsi = load_yaml_guess_indent(text)  # how far a `- ` dash sits inside its parent key
    bsi = bsi or 0
    indents = [len(l) - len(l.lstrip(" ")) for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    mapping = min((i for i in indents if i > 0), default=2)
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=mapping, sequence=bsi + 2, offset=bsi)
    return y


def _events(on):
    """Names of the trigger events of an `on:` value in any form (str, list, mapping); malformed shapes give []."""
    if isinstance(on, dict):
        return list(on.keys())
    if isinstance(on, str):
        return [on]
    if isinstance(on, list):
        return [e for e in on if isinstance(e, str)]
    return []


def _on_map(wf):
    """Return the `on` block as a mapping, converting `on: push` / `on: [a, b]` forms in place."""
    on = wf.get("on")
    if isinstance(on, dict):
        return on
    m = CommentedMap()
    for ev in _events(on):
        m[ev] = None
    wf["on"] = m
    return m


def _insert_after(cmap, after_key, key, value):
    keys = list(cmap.keys())
    pos = keys.index(after_key) + 1 if after_key in keys else len(keys)
    cmap.insert(pos, key, value)


def _flow_list(items):
    seq = CommentedSeq(items)
    seq.fa.set_flow_style()
    return seq


def s1(wf, timeout):
    """timeout: minutes for every job (one value, e.g. --timeout), or {job key: minutes} from the run history of
    each job (savings.job_timeouts); with a mapping, a job without an entry is left unchanged."""
    out = []
    for name, job in _jobs(wf).items():
        minutes = timeout.get(name) if isinstance(timeout, dict) else timeout
        if minutes and "timeout-minutes" not in job:
            _insert_after(job, "runs-on", "timeout-minutes", minutes)
            out.append(("S1", name))
    return out


PER_PR_GROUP = re.compile(r"github\.(ref|ref_name|head_ref|run_id|run_number|sha)\b|github\.event\.(number|pull_request)\b")


def _group_per_pr(group):
    """True when a concurrency group separates pull requests (it contains the ref, head ref, PR number, ...)."""
    return bool(PER_PR_GROUP.search(str(group or "")))


def s2(wf, repo, branch):
    """Cancel superseded runs for pull_request events only; push runs (deploys, releases) keep running."""
    on = wf.get("on")
    events = _events(on)
    if "pull_request" not in events:
        return []
    c = wf.get("concurrency")
    if cancels(c) or explicit_no_cancel(c):
        return []                          # an explicit `cancel-in-progress: false` is a decision: keep it
    jobs = list(_jobs(wf).values())
    if jobs and all(cancels(j.get("concurrency")) for j in jobs):
        return []                          # every job already cancels (the detector reports no S2 either)
    if any(explicit_no_cancel(j.get("concurrency")) for j in jobs):
        return []                          # a job (e.g. a deployment) opted out of cancellation: keep it (v1.3)
    if c is not None and not _group_per_pr(c.get("group") if isinstance(c, dict) else c):
        # v0.12: an existing group without a per-ref part (e.g. `group: ci`, `concurrency: deploy-prod`) is
        # shared by all pull requests (and maybe by deployments); cancelling in it would let one PR cancel
        # another PR's run, so the repair is skipped and the finding stays reported
        return []
    group = c.get("group") if isinstance(c, dict) else c
    if "workflow_call" in events and (c is None or "github.workflow" in str(group)):
        # v1.4: in a called workflow `github.workflow` is the caller's name, so caller and callee would get the
        # same group and could cancel or block each other; the finding stays reported
        return []
    if isinstance(c, dict):
        c["cancel-in-progress"] = CANCEL_PR_ONLY
        return [("S2", "workflow")]
    block = CommentedMap()
    block["group"] = c if isinstance(c, str) else CONCURRENCY_GROUP
    block["cancel-in-progress"] = CANCEL_PR_ONLY
    if c is None:
        _insert_after(wf, "on", "concurrency", block)
    else:
        wf["concurrency"] = block          # `concurrency: <group>` string form
    return [("S2", "workflow")]


LOCK_FILES = {"npm": "package-lock.json", "yarn": "yarn.lock", "pnpm": "pnpm-lock.yaml"}


def _cache_input(action, lines, earlier_uses, with_=None):
    """(cache, cache-dependency-path or None) for a setup action, chosen from the job's install
    commands, or None when no choice is safe. setup-node and setup-python fail the job when the
    lock / requirements file for the chosen cache is missing, so only commands that imply that
    file are used: `npm ci` (needs package-lock.json), yarn with --frozen-lockfile / --immutable,
    pnpm only after pnpm/action-setup (setup-node needs pnpm installed), pip with -r <literal file path>.
    `lines` are (directory, command) pairs (see run_lines): when the install command runs in a
    subdirectory, the lock / requirements file is looked up there (cache-dependency-path); when the
    directory is not a literal path the repair is skipped. A setup-gradle / gradle-build-action step
    already caches Gradle, and setup-node's `package-manager-cache: false` switches caching off on
    purpose: both are respected."""
    def first(pattern):
        return next(((d, c) for d, c in lines if re.search(pattern, c)), None)

    def in_dir(d, file):
        return file if d == "" else f"{d}/{file}"

    with_ = with_ if isinstance(with_, dict) else {}
    if action == "actions/setup-node":
        if str(with_.get("package-manager-cache", "")).lower() == "false":
            return None
        for cache, pattern in (("npm", r"\bnpm ci\b"), ("yarn", r"\byarn\b.*--(frozen-lockfile|immutable)\b"),
                               ("pnpm", r"\bpnpm (i|install)\b")):
            hit = first(pattern)
            if not hit:
                continue
            if cache == "pnpm" and not any(u.startswith("pnpm/action-setup") for u in earlier_uses):
                return None
            d = hit[0]
            if d is None:
                return None
            return cache, (None if d == "" else in_dir(d, LOCK_FILES[cache]))
    elif action == "actions/setup-python":
        for d, c in lines:
            m = PIP_REQUIREMENTS.search(c)
            if not m:
                continue
            path = m.group(1).strip("'\"")
            # a literal file path only: setup-python does not expand shell or ${{ }} variables, and the
            # lazy match can also catch another tool's -r (`pip install $(jq -r '...' f.json)`)
            if d is None or not re.fullmatch(r"[\w./-]+", path):
                return None
            return "pip", posixpath.normpath(in_dir(d, path))
    elif action == "actions/setup-java":
        if first(r"(^|[\s/])mvnw?\b"):
            return "maven", None
        if first(r"(^|[\s/])gradlew?\b"):
            return "gradle", None
    elif action == "actions/setup-go":
        hit = first(r"\bgo (build|test|vet|install|run|mod download|generate)\b")
        if hit:
            d = hit[0]
            if d is None:
                return None
            return True, (None if d == "" else in_dir(d, "go.sum"))
    return None


CACHE_DIR_VARS = {"actions/setup-node": ("npm_config_cache", "YARN_CACHE_FOLDER", "PNPM_STORE_DIR"),
                  "actions/setup-python": ("PIP_CACHE_DIR",),
                  "actions/setup-go": ("GOMODCACHE", "GOCACHE"),
                  "actions/setup-java": ("MAVEN_OPTS", "GRADLE_USER_HOME")}


def _cache_redirected(wf, job, action):
    """True when the workflow or job sets the package manager's cache directory itself (for example a signed
    release build that wants fresh caches): a setup-action cache of the default directory would not be used."""
    names = CACHE_DIR_VARS.get(action, ())
    text = repr(wf.get("env")) + repr(job) if names else ""
    if action == "actions/setup-java":
        return "maven.repo.local" in text or "GRADLE_USER_HOME" in text
    return any(n.lower() in text.lower() for n in names)


def _checked_out_before(earlier_steps, dependency_path, anywhere=False):
    """True when an actions/checkout step before the setup action puts the repository where the lock / requirements
    file is looked up: the root (no `path:`) or the directory that `dependency_path` lies in. anywhere: the action
    searches the whole workspace (setup-java hashes **/pom.xml or **/*.gradle*), so any checkout will do."""
    target = posixpath.normpath(dependency_path) if dependency_path else ""
    for s in earlier_steps:
        if not str(s.get("uses", "")).startswith("actions/checkout"):
            continue
        if anywhere:
            return True
        p = _norm_dir((s.get("with") if isinstance(s.get("with"), dict) else {}).get("path"))
        if p == "" or (p is not None and target and (target == p or target.startswith(p + "/"))):
            return True
    return False


# first major version of each setup action that has the `cache:` input
CACHE_SINCE = {"actions/setup-node": 2, "actions/setup-python": 2, "actions/setup-java": 2, "actions/setup-go": 3}


def _too_old_to_cache(action, uses):
    """True for a version tag below CACHE_SINCE (`@v1`, `@v2.1.0`); a commit SHA or branch name is not judged."""
    m = re.fullmatch(r"v?(\d{1,3})(\.\d+)*", uses.partition("@")[2])
    return bool(m) and int(m.group(1)) < CACHE_SINCE[action]


def s3(wf, repo, branch):
    out = []
    for name, job in _jobs(wf).items():
        steps = _steps(job)
        if any(str(s.get("uses", "")).startswith("actions/cache") or
               (str(s.get("uses", "")).startswith(SETUP_ACTIONS) and (s.get("with") if isinstance(s.get("with"), dict) else {}).get("cache"))
               for s in steps):
            continue
        lines = run_lines(wf, job, steps)
        all_uses = [str(p.get("uses", "")) for p in steps]
        gradle_cached = any(u.startswith(GRADLE_CACHE_ACTIONS) for u in all_uses)
        fixed = False
        for i, s in enumerate(steps):
            uses = str(s.get("uses", ""))
            action = next((a for a in SETUP_ACTIONS if uses.startswith(a)), None)
            if s.get("with") is not None and not isinstance(s.get("with"), dict):
                continue   # malformed `with:` (not a mapping): leave it alone
            if not action or (isinstance(s.get("with"), dict) and "cache" in s["with"]):
                continue   # not a setup action, or cache set explicitly (e.g. `cache: false`): respect it
            if action == "actions/setup-java" and gradle_cached and not any(re.search(r"(^|[\s/])mvnw?\b", c) for _, c in lines):
                continue   # a Gradle action in the job already manages the Gradle cache
            if _cache_redirected(wf, job, action):
                continue   # the job points the package manager at its own cache directory on purpose (v0.12)
            if _too_old_to_cache(action, uses):
                continue   # v1.4: this major version of the setup action has no `cache:` input
            choice = _cache_input(action, lines, all_uses[:i], s.get("with"))
            if choice is None:
                continue
            cache, dependency_path = choice
            if not _checked_out_before(steps[:i], dependency_path, anywhere=action == "actions/setup-java"):
                continue   # the setup action would look for the lock file before the sources exist (v0.12)
            if not isinstance(s.get("with"), dict):
                s["with"] = CommentedMap()
            s["with"]["cache"] = cache
            if dependency_path:
                s["with"]["cache-dependency-path"] = dependency_path
            fixed = True
        if fixed:
            out.append(("S3", name))
    return out


def s5(wf, repo, branch):
    on = wf.get("on")
    events = _events(on)
    if "schedule" not in events or not valid_repo(repo):   # repo ends up inside an `if:` expression: validated
        return []
    jobs = _jobs(wf)
    if not jobs or any("github.repository" in str(j.get("if", "")) for j in jobs.values()):
        return []
    guard = f"github.event_name != 'schedule' || github.repository == '{repo}'"
    out = []
    for name, job in jobs.items():
        if "if" not in job:
            # only scheduled runs are stopped in forks; push / pull_request runs in forks keep running
            _insert_after(job, "runs-on", "if", guard)
            out.append(("S5", name))
        elif isinstance(job["if"], str) and job["if"].strip():
            # v0.12: a job with its own condition is guarded too (before, it was left running in forks);
            # the developers' condition is kept unchanged and combined with the guard
            old = job["if"].strip()
            m = re.fullmatch(r"\$\{\{(.*)\}\}", old, re.S)
            old = m.group(1).strip() if m else old
            if "${{" in old:
                continue   # v1.4: several ${{ }} parts cannot be combined into one valid condition
            job["if"] = f"({old}) && ({guard})"
            out.append(("S5", name))
    return out


def s6(wf, repo, branch):
    on = wf.get("on")
    events = _events(on)
    if not ("push" in events and "pull_request" in events) or not branch:
        return []
    on = _on_map(wf)
    push = on["push"]
    if not isinstance(push, dict):
        push = CommentedMap()
        on["push"] = push
    if any(k in push for k in ("branches", "branches-ignore", "tags", "tags-ignore")):
        # branches + branches-ignore is invalid; adding branches to a tags filter makes the
        # workflow also run on every push to the default branch
        return []
    push.insert(0, "branches", _flow_list([branch]))
    return [("S6", "on.push")]


def _approval_gated(wf, name):
    """True when a job that `needs` job `name` declares an `environment` (deployments may wait for approval,
    so artifacts of `name` can be needed after the default period of a run)."""
    for other in _jobs(wf).values():
        needs = other.get("needs")
        needs = [needs] if isinstance(needs, str) else (needs or [])
        if name in needs and other.get("environment"):
            return True
    return False


def _ends_document(node, target):
    """True when `target` is the last thing in the document: it is reached by always taking the last child."""
    while node and isinstance(node, (dict, list)):
        if node is target:
            return True
        node = list(node.values())[-1] if isinstance(node, dict) else node[-1]
    return False


def s8(wf, repo, branch, open_end=False):
    """open_end: the file has no final newline. A key appended after its last line would need that line to be
    terminated, which edits it (and turns a `path: |` block there into `|-`), so the key goes above the last key."""
    out = []
    for name, job in _jobs(wf).items():
        if _approval_gated(wf, name):
            continue
        for s in _steps(job):
            if not str(s.get("uses", "")).startswith("actions/upload-artifact"):
                continue
            with_ = s.get("with")
            if isinstance(with_, dict) and "retention-days" in with_:
                continue   # set explicitly by the developers (e.g. 90 days for a release bundle): keep it
            if with_ is not None and not isinstance(with_, dict):
                continue   # malformed `with:` (not a mapping): leave it to the developers
            if not isinstance(with_, dict):
                with_ = CommentedMap()
                s["with"] = with_
            if open_end and with_ and _ends_document(wf, with_):
                with_.insert(len(with_) - 1, "retention-days", RETENTION_DAYS)
            else:
                with_["retention-days"] = RETENTION_DAYS
            out.append(("S8", name))
    return out


REPAIRS = [s2, s3, s5, s6, s8]   # s1 needs a timeout, see repair()


REPAIR_VERSION = "0.12"
COMMENT_ABOUT_CANCEL = re.compile(r"#.*\b(concurrency|cancel-in-progress|cancelled runs|canceled runs)\b", re.I)


def repair(text, repo=None, default_branch=None, timeout=None, smells=None):
    """Apply all repairs, or only those in `smells` (e.g. {"S3"}). Returns (fixed_text, applied).
    S1 needs timeout (minutes for all jobs, or {job key: minutes} from each job's run history),
    S5 needs repo, S6 needs default_branch.
    Files that are not valid YAML are returned unchanged (the detector skips them too).

    Safety net (v0.10): the repaired file must keep the same jobs, steps, actions and commands. If the
    round-trip editor changes them (it once moved a comment into a literal `run` block), the repairs are
    applied one smell at a time and only those that keep the steps are kept. An S2 repair is skipped when a
    comment in the file mentions concurrency or cancelled runs (developers explain deliberate omissions there).
    A file with Windows line endings (CRLF throughout) is repaired as LF and written back with CRLF, so that the
    diff shows only the repair (v0.12; before, every line of such a file changed)."""
    if "\r\n" in text and text.count("\r\n") == text.count("\n"):
        fixed, applied = repair(text.replace("\r\n", "\n"), repo, default_branch, timeout, smells)
        return (fixed.replace("\n", "\r\n"), applied) if applied else (text, [])
    fixed, applied = _repair_once(text, repo, default_branch, timeout, smells)
    if not applied or _same_steps(text, fixed):
        return fixed, applied
    cur, kept = text, []
    for sid in ("S1", "S2", "S3", "S5", "S6", "S8"):
        if smells is not None and sid not in smells:
            continue
        t2, ap = _repair_once(cur, repo, default_branch, timeout, {sid})
        if ap and _same_steps(text, t2):
            cur, kept = t2, kept + ap
    return cur, kept


def _same_steps(original, fixed):
    try:
        return _skeleton(original) == _skeleton(fixed)
    except (pyyaml.YAMLError, AttributeError, TypeError):
        return False


def _repair_once(text, repo=None, default_branch=None, timeout=None, smells=None):
    try:
        y = _yaml(text)
        wf = y.load(text)
    except YAMLError:
        return text, []
    if not isinstance(wf, dict):
        return text, []
    applied = s1(wf, timeout) if timeout and (smells is None or "S1" in smells) else []
    for fix in REPAIRS:
        if smells is not None and fix.__name__.upper() not in smells:
            continue
        if fix is s2 and COMMENT_ABOUT_CANCEL.search(text):
            continue
        options = {"open_end": not text.endswith("\n")} if fix is s8 else {}
        applied.extend(fix(wf, repo, default_branch, **options))
    if not applied:
        return text, []
    buf = io.StringIO()
    y.dump(wf, buf)
    return _place_blank_lines(text, _minimize(text, buf.getvalue())), applied


def _indent(line):
    return len(line) - len(line.lstrip(" "))


# bandit B506 is a false positive below: _FAST_LOADER is always CSafeLoader or SafeLoader
_FAST_LOADER = getattr(pyyaml, "CSafeLoader", pyyaml.SafeLoader)   # libyaml when installed: same result, faster


def _load(text):
    try:
        return True, pyyaml.load(text, Loader=_FAST_LOADER)  # nosec B506
    except pyyaml.YAMLError:
        return False, None


def _merge(old, new, keep_headers=False):
    """Lines of a changed block: lines whose content is unchanged keep their original text; added lines
    are shifted by the indentation difference of the closest kept line above them.
    keep_headers: a `|` / `>` header also counts as unchanged when only a `-` was added to it (ruamel does that
    when the original file ends inside the block without a newline)."""
    out, shift = [], 0
    def key(l):                                  # lines equal up to whitespace keep their original text
        k = "".join(l.split())
        return re.sub(r"([|>]\d?)-$", r"\1", k) if keep_headers else k
    sm = difflib.SequenceMatcher(None, [key(l) for l in old], [key(l) for l in new], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                out.append(old[i])
                if new[j].strip():
                    shift = _indent(old[i]) - _indent(new[j])
        else:
            for line in new[j1:j2]:
                out.append(" " * max(0, _indent(line) + shift) + line.lstrip(" ") if line.strip() else line)
            out.extend(l for l in old[i1:i2] if not l.strip())   # keep blank lines (no data)
    return out


def _minimize(original, fixed):
    """ruamel rewrites some unrelated formatting (indentation style, spaces in flow collections, trailing
    spaces, blank lines). Put back the original text of every changed block whose original form gives
    exactly the same YAML data as the repaired file, so the diff shows only the repair."""
    ok, target = _load(fixed)
    if not ok:
        return fixed
    a, b = original.splitlines(), fixed.splitlines()
    end = "\n" if original.endswith("\n") else ""
    # whole file at once: keeps a re-indented list consistent
    wholes = ["\n".join(_merge(a, b, keep)) + end for keep in (True, False)]
    chosen = []                                   # (old block, new block) per changed hunk
    pieces = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        pieces.append(a[i1:i2] if op == "equal" else None)
        if op != "equal":
            chosen.append((len(pieces) - 1, a[i1:i2], b[j1:j2]))
    current = {k: new for k, _, new in chosen}

    def render():
        lines = [l for k, p in enumerate(pieces) for l in (p if p is not None else current[k])]
        return "\n".join(lines) + end

    for k, old, new in chosen:
        for candidate in (old, _merge(old, new, True), _merge(old, new)):
            if candidate == current[k]:
                continue
            keep = current[k]
            current[k] = candidate
            if _load(render()) == (True, target):
                break
            current[k] = keep
    candidates = [render()] + [w for w in wholes if _load(w) == (True, target)]
    return min(candidates, key=lambda t: _changed_lines(original, t))


def _place_blank_lines(original, fixed):
    """ruamel keeps the blank lines (and the comments after them) that follow a value attached to that value, so
    an added block can land on the wrong side of a blank line:
      - a key added to a job, step or `with:` mapping ends up after the separator, apart from its siblings:
        it is moved above the blank line;
      - a top-level block (`concurrency:`) ends up glued to the section above it, with the blank line only below:
        a blank line is added above it, as the file separates its sections that way.
    The result is used only when it loads to the same data."""
    a, lines = original.splitlines(), fixed.splitlines()
    column = lambda l: len(l) - len(l.lstrip(" -"))      # where the keys of a line start (`- uses:` included)
    opcodes = difflib.SequenceMatcher(None, a, lines, autojunk=False).get_opcodes()
    for j1, j2 in [(j1, j2) for op, _, _, j1, j2 in reversed(opcodes) if op == "insert"]:
        block = lines[j1:j2]
        if not block[0].strip():
            continue
        indent = _indent(block[0])
        if not indent:
            if j1 and lines[j1 - 1].strip() and j2 < len(lines) and not lines[j2].strip():
                lines.insert(j1, "")
            continue
        gap = j1
        while gap and (not lines[gap - 1].strip() or lines[gap - 1].lstrip().startswith("#")):
            gap -= 1
        blank = next((i for i in range(gap, j1) if not lines[i].strip()), None)
        after = next((l for l in lines[j2:] if l.strip() and not l.lstrip().startswith("#")), "")
        # only a key that follows a sibling: under its parent (`push:`, blank, new first key) it stays
        if blank is not None and gap and column(lines[gap - 1]) >= indent and _indent(after) <= indent:
            lines[blank:j2] = block + lines[blank:j1]
    result = "\n".join(lines) + ("\n" if fixed.endswith("\n") else "")
    ok, data = _load(fixed)
    return result if ok and _load(result) == (True, data) else fixed


def _changed_lines(original, fixed):
    return sum(1 for l in difflib.unified_diff(original.splitlines(), fixed.splitlines(), lineterm="", n=0)
               if l[:1] in "+-" and l[:3] not in ("+++", "---"))


def diff(original, fixed, name="workflow.yml"):
    return "".join(difflib.unified_diff(original.splitlines(True), fixed.splitlines(True),
                                        f"a/{name}", f"b/{name}"))


def _skeleton(text):
    wf = pyyaml.safe_load(text)
    if not isinstance(wf, dict) or not isinstance(wf.get("jobs"), dict):
        return []
    return [(job, [(s.get("uses"), s.get("run")) for s in (cfg.get("steps") or []) if isinstance(s, dict)])
            for job, cfg in ((wf.get("jobs") or {}).items()) if isinstance(cfg, dict)]


ACTIONLINT_TIMEOUT = 60   # seconds for one file; real workflow files take well under a second


class ActionlintError(RuntimeError):
    """actionlint could not check a file (not installed, timed out, crashed, or unreadable output). The safety
    check is then unknown, so the repair must not be offered; it is never counted as "no new error"."""


@functools.lru_cache(maxsize=4096)
def actionlint_errors(text):
    """Set of (kind, message) that actionlint reports for a workflow text.
    Line numbers are left out because a repair shifts lines.
    actionlint exits with 0 (no error) or 1 (errors found, listed on stdout); any other exit code, a timeout or
    output that is not its JSON list raises ActionlintError instead of being read as "no errors"."""
    exe = shutil.which("actionlint") or shutil.which("actionlint", path=os.path.dirname(sys.executable))
    if exe is None:
        raise ActionlintError("actionlint not found on PATH: pip install -r requirements.txt")
    try:
        proc = subprocess.run([exe, "-format", "{{json .}}", "-"], input=text, capture_output=True,  # nosec B603
                              text=True, encoding="utf-8", timeout=ACTIONLINT_TIMEOUT)
    except subprocess.TimeoutExpired as e:
        raise ActionlintError(f"actionlint did not finish within {ACTIONLINT_TIMEOUT} s") from e
    except OSError as e:
        raise ActionlintError(f"actionlint could not be started: {e}") from e
    if proc.returncode not in (0, 1):
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise ActionlintError(f"actionlint failed (exit code {proc.returncode})"
                              + (f": {detail[0]}" if detail else ""))
    try:
        errors = json.loads(proc.stdout or "[]")
        return {(e["kind"], e["message"]) for e in errors}
    except (ValueError, TypeError, KeyError) as e:
        raise ActionlintError("actionlint output could not be read") from e


def check(original, fixed, applied):
    """RQ3 safety checks: parses, repaired smells are gone, jobs/steps unchanged,
    and the repair adds no actionlint error that the original did not already have."""
    try:
        pyyaml.safe_load(fixed)
        parses = True
    except pyyaml.YAMLError:
        parses = False
    # compare per location: a smell left in a job that was not repaired (skipped as unsafe) does not
    # count against the repairs that were made. S2 / S5 are reported for the whole workflow.
    # S8: an explicit retention-days above 30 is kept on purpose by the repair (v0.9), so only the
    # "without retention-days" findings count as remaining waste
    remaining = {(s, loc) for s, loc, msg in detect(fixed)
                 if not (s == "S8" and "without retention-days" not in msg)} if parses else set()
    still_there = [(s, loc) for s, loc in applied if (s, loc) in remaining or (s, "workflow") in remaining]
    return {
        "parses": parses,
        "smells_removed": parses and not still_there,
        "steps_unchanged": parses and _skeleton(original) == _skeleton(fixed),
        "no_new_actionlint_errors": not (actionlint_errors(fixed) - actionlint_errors(original)),
    }
