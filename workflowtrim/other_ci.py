"""Detect-only checks for GitLab CI (.gitlab-ci.yml) and Jenkins (Jenkinsfile) (v1.4, experimental).

The same waste smells as for GitHub Actions, translated to each system. Nothing is repaired, and these checks
have not been evaluated on a labelled data set: they are not part of the WorkflowTrim study, which covers GitHub
Actions only. Both functions return a list of (smell, location, message, line), or None when the text is not a
file of that system. A message that starts with ADVISORY is one the file alone cannot decide.

GitLab: S1 no `timeout`, S2 no `interruptible` job, S3 dependencies installed without `cache`, S4 no
`rules:changes` (advisory), S6 branch and merge-request pipelines for one commit, S7 GIT_DEPTH 0, S8 artifacts
without a short `expire_in`. Settings of files pulled in with `include:` or `extends:` from another file cannot
be seen, so findings that such a file could settle are then advisory.
Jenkins: S1 no `timeout`, S2 superseded builds not aborted, S7 `shallow: false`, S8 artifacts archived without
`buildDiscarder`. Text analysis of the Jenkinsfile (comments and string contents ignored)."""
import re

import yaml

from .rules import ADVISORY

GITLAB_KEYWORDS = {"stages", "variables", "default", "workflow", "include", "image", "services", "cache",
                   "before_script", "after_script", "spec", "types"}
INSTALL = re.compile(r"\b(npm (ci|install)|yarn( install)?\b|pnpm (install|i)\b|pip3? install|poetry install|mvnw? |"
                     r"gradlew? |bundle install|go (build|test|mod download)|composer install|cargo (build|test))")


class _Loader(yaml.SafeLoader):
    """SafeLoader that also reads GitLab's own tags (`!reference [...]`) instead of failing on them."""


def _ignore_tag(loader, suffix, node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_scalar(node)


_Loader.add_multi_constructor("!", _ignore_tag)


def _load(text):
    """(mapping, {top-level key: line}) of the last document that is a mapping (a `spec:` header comes first), or None."""
    try:
        docs = list(yaml.load_all(text, Loader=_Loader))
        nodes = list(yaml.compose_all(text, Loader=_Loader))
    except (yaml.YAMLError, ValueError, TypeError):
        return None
    for data, node in zip(reversed(docs), reversed(nodes)):
        if isinstance(data, dict):
            lines = {k.value: k.start_mark.line + 1 for k, _ in node.value if isinstance(k, yaml.ScalarNode)}
            return data, lines
    return None


def _merge(base, over):
    """GitLab's `extends` merge: mappings merge key by key, everything else is replaced."""
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _resolve(name, data, seen=()):
    """(job with its `extends` chain merged, True when a parent is not defined in this file)."""
    job = data.get(name)
    if not isinstance(job, dict):
        return {}, True
    parents = job.get("extends") or []
    parents = [parents] if isinstance(parents, str) else parents
    merged, missing = {}, False
    for p in parents:
        if not isinstance(p, str) or p in seen:
            missing = True
            continue
        parent, lost = _resolve(p, data, seen + (name,))
        merged, missing = _merge(merged, parent), missing or lost
    return _merge(merged, job), missing


def _script(job, data):
    """The shell lines of a job (its before_script falls back to the default one)."""
    default = data.get("default") if isinstance(data.get("default"), dict) else {}
    parts = [job.get("before_script", default.get("before_script", data.get("before_script"))), job.get("script")]
    out = []

    def flat(v):
        if isinstance(v, list):
            for x in v:
                flat(x)
        elif isinstance(v, str):
            out.extend(l for l in v.splitlines() if not l.lstrip().startswith("#"))
    flat(parts)
    return "\n".join(out)


def _uses_merge_requests(job):
    rules = job.get("rules")
    if isinstance(rules, list) and any("merge_request" in str(r) for r in rules):
        return True
    return "merge_requests" in str(job.get("only", ""))


def _has_changes(value):
    if isinstance(value, dict):
        return "changes" in value or any(_has_changes(v) for v in value.values())
    return isinstance(value, list) and any(_has_changes(v) for v in value)


def detect_gitlab(text):
    loaded = _load(text)
    if loaded is None:
        return None
    data, lines = loaded
    names = [k for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)
             and k not in GITLAB_KEYWORDS and not k.startswith(".")]
    jobs = {}
    for name in names:
        job, missing = _resolve(name, data)
        if "script" in job or "extends" in job or "trigger" in job or "run" in job:
            jobs[name] = (job, missing)
    if not jobs and "include" not in data:
        return None
    default = data.get("default") if isinstance(data.get("default"), dict) else {}
    variables = data.get("variables") if isinstance(data.get("variables"), dict) else {}
    included = "include" in data
    out = []

    def add(smell, location, message, unsure=False):
        line = lines.get(location) if location != "workflow" else lines.get("workflow", 1)
        out.append((smell, location, (ADVISORY + message + " (settings from other files are not visible)"
                                      if unsure else message), line))

    def setting(job, key):
        return job.get(key, default.get(key))

    real = {n: (j, m) for n, (j, m) in jobs.items() if "trigger" not in j}     # bridge jobs run no script
    for name, (job, missing) in real.items():
        unsure = included or missing
        if setting(job, "timeout") is None:
            add("S1", name, "no `timeout:`: a hung job runs until the project's timeout (60 minutes by default)", unsure)
        cache = job.get("cache", default.get("cache", data.get("cache")))
        if INSTALL.search(_script(job, data)) and not cache:
            add("S3", name, "installs dependencies without `cache:`, so every run downloads them again", unsure)
        job_vars = job.get("variables") if isinstance(job.get("variables"), dict) else {}
        if str(job_vars.get("GIT_DEPTH", variables.get("GIT_DEPTH", ""))).strip() == "0":
            add("S7", name, "GIT_DEPTH 0 clones the entire history")
        artifacts = setting(job, "artifacts")
        if isinstance(artifacts, dict) and artifacts.get("paths"):
            expire = str(artifacts.get("expire_in", "")).strip().lower()
            if not expire:
                add("S8", name, "artifacts without `expire_in:` are kept for the instance default "
                                "(30 days on GitLab.com)", unsure)
            elif expire == "never":
                add("S8", name, ADVISORY + "artifacts are kept forever (`expire_in: never`, explicit)")

    if real:
        workflow = data.get("workflow") if isinstance(data.get("workflow"), dict) else {}
        auto = workflow.get("auto_cancel") if isinstance(workflow.get("auto_cancel"), dict) else {}
        if str(auto.get("on_new_commit", "")) == "none":
            add("S2", "workflow", ADVISORY + "superseded pipelines are not cancelled "
                                             "(`auto_cancel: on_new_commit: none`, a deliberate choice)")
        elif not any(setting(j, "interruptible") is True for j, _ in real.values()):
            add("S2", "workflow", "no job is `interruptible: true`, so a superseded pipeline keeps running",
                included or any(m for _, m in real.values()))
        if not _has_changes(workflow.get("rules")) and not any(
                _has_changes(j.get("rules")) or _has_changes(j.get("only")) for j, _ in jobs.values()):
            add("S4", "workflow", ADVISORY + "no `rules: changes:`: documentation-only changes run the whole pipeline")
        if not workflow.get("rules") and any(_uses_merge_requests(j) for j, _ in jobs.values()) and any(
                not ({"rules", "only", "except"} & set(j)) for j, _ in jobs.values()):
            add("S6", "workflow", "no `workflow: rules:`: a commit on a merge request starts a branch pipeline and a "
                                  "merge-request pipeline", included)
    return sorted(out, key=lambda f: (f[0], f[3] or 0))


def _code_only(text):
    """The Jenkinsfile with comments and string contents replaced by spaces; line numbers stay."""
    out, i, n = list(text), 0, len(text)

    def blank(a, b):
        for j in range(a, b):
            if out[j] != "\n":
                out[j] = " "
    while i < n:
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            blank(i, end)
            i = end
        elif text[i] in "'\"":
            quote = text[i] * 3 if text.startswith(text[i] * 3, i) else text[i]
            j = i + len(quote)
            while j < n and not text.startswith(quote, j):
                if len(quote) == 1 and text[j] == "\n":
                    break
                j += 2 if text[j] == "\\" else 1
            blank(i + len(quote), min(j, n))
            i = j + len(quote)
        else:
            i += 1
    return "".join(out)


def detect_jenkins(text):
    code = _code_only(text)
    start = re.search(r"\b(pipeline|node)\b\s*(\([^)]*\))?\s*\{", code)
    if not start:
        return None

    def line_of(match):
        return code.count("\n", 0, match.start()) + 1
    top = line_of(start)
    out = []
    if not re.search(r"\btimeout\s*\(", code):
        out.append(("S1", "pipeline", "no `timeout`: a hung build holds its executor until someone aborts it", top))
    if not re.search(r"\babortPrevious\s*:\s*true|\bmilestone\b", code):
        out.append(("S2", "pipeline", "superseded builds are not aborted (no `disableConcurrentBuilds"
                                      "(abortPrevious: true)`)", top))
    shallow = re.search(r"\bshallow\s*:\s*false", code)
    if shallow:
        out.append(("S7", "checkout", "`shallow: false` clones the entire history", line_of(shallow)))
    archive = re.search(r"\barchiveArtifacts\b", code)
    if archive and not re.search(r"\bbuildDiscarder\b", code):
        out.append(("S8", "archiveArtifacts", "artifacts are archived without `buildDiscarder`: they are kept until "
                                              "the job's own settings delete old builds", line_of(archive)))
    return out
