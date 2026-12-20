"""GitLab CI (.gitlab-ci.yml), experimental: not evaluated on a labelled data set, not part of the study.

Detects S1 no `timeout`, S2 no `interruptible` job, S3 dependencies installed without `cache`, S4 no
`rules:changes` (advisory), S6 branch and merge-request pipelines for one commit, S7 GIT_DEPTH 0, S8 artifacts
without a short `expire_in`. Settings of files pulled in with `include:` or `extends:` from another file cannot
be seen, so findings that such a file could settle are then advisory.
Repairs only insert lines: S1 (with your own minutes), S2 (never on a deployment-like job), S3 (npm, pip,
Gradle), S8. There is no offline linter: validate a repaired file with GitLab's CI Lint."""
import re

import yaml

from ..rules import ADVISORY
from .base import BY_HAND, DEPLOY, Platform, insert_lines, minutes_for, only_inserted, smells_gone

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


def _deploy_like(name, job, data):
    words = " ".join([str(name), str(job.get("stage", "")), _script(job, data)])
    return "environment" in job or "resource_group" in job or bool(DEPLOY.search(words))


def _cancellable_deploys(data):
    """Names of the deployment-like jobs that end up `interruptible: true`, also through `extends` or `<<:`."""
    default = data.get("default") if isinstance(data.get("default"), dict) else {}
    out = set()
    for name, value in data.items():
        if not isinstance(value, dict) or name in GITLAB_KEYWORDS or str(name).startswith("."):
            continue
        job, _ = _resolve(name, data)
        if _deploy_like(name, job, data) and job.get("interruptible", default.get("interruptible")) is True:
            out.add(name)
    return out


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


CACHES = [  # (command, variable, path, key file)
    (re.compile(r"\bnpm (ci|install)\b"), "npm_config_cache", ".npm/", "package-lock.json"),
    (re.compile(r"\bpip3? install\b"), "PIP_CACHE_DIR", ".cache/pip/", "requirements.txt"),
    (re.compile(r"\bgradlew? "), "GRADLE_USER_HOME", ".gradle/", "gradle/wrapper/gradle-wrapper.properties"),
]


def _entry(node, key):
    if isinstance(node, yaml.MappingNode):
        for k, v in node.value:
            if isinstance(k, yaml.ScalarNode) and k.value == key:
                return k, v
    return None, None


def _slot(key, value):
    """(line, indent) where a new child of a block mapping can be inserted, or None (flow style, alias)."""
    if not isinstance(value, yaml.MappingNode) or value.flow_style or not value.value:
        return None
    first = value.value[0][0]
    if first.start_mark.line <= key.start_mark.line or first.start_mark.column <= key.start_mark.column:
        return None
    return first.start_mark.line, " " * first.start_mark.column


def repair_gitlab(text, timeout=None):
    found = detect_gitlab(text)
    if not found:
        return text, [], []
    data, _ = _load(text)
    root = [n for n in yaml.compose_all(text, Loader=_Loader) if isinstance(n, yaml.MappingNode)][-1]
    inserts, applied, left = {}, [], []

    def add(at, lines):
        inserts.setdefault(at, []).extend(lines)

    def job_slot(name):
        return _slot(*_entry(root, name))

    for smell, loc, msg, _ in found:
        if msg.startswith("advisory: "):
            if smell != "S4":
                left.append((smell, loc, "advisory: it may be settled in another file or is deliberate"))
            else:
                left.append((smell, loc, BY_HAND[smell]))
            continue
        if smell in BY_HAND:
            left.append((smell, loc, BY_HAND[smell]))
        elif smell == "S1":
            minutes, slot = minutes_for(timeout, loc), job_slot(loc)
            if minutes is None:
                left.append((smell, loc, "give --timeout or --job-timeout with minutes from your own job history"))
            elif slot is None:
                left.append((smell, loc, "the job is written in flow style or as an alias"))
            else:
                add(slot[0], [f"{slot[1]}timeout: {minutes}m"])
                applied.append((smell, loc))
        elif smell == "S2":
            done = 0
            before = _cancellable_deploys(data)
            for name in data:
                if not isinstance(data[name], dict) or str(name).startswith(".") or job_slot(name) is None:
                    continue
                job, _ = _resolve(name, data)
                if "script" not in job or "interruptible" in job:
                    continue
                if _deploy_like(name, job, data):
                    continue
                slot = job_slot(name)
                line = f"{slot[1]}interruptible: true"
                # a deployment may inherit this job's settings (`extends`, `<<: *anchor`): try the line first
                trial = _load(insert_lines(text, {slot[0]: [line]}))
                if trial is None or _cancellable_deploys(trial[0]) - before:
                    continue
                add(slot[0], [line])
                done += 1
            if done:
                applied.append((smell, loc))
            else:
                left.append((smell, loc, "no job is clearly safe to cancel (deployments are never made interruptible)"))
        elif smell == "S3":
            job, _ = _resolve(loc, data)
            slot = job_slot(loc)
            match = next((c for c in CACHES if c[0].search(_script(job, data))), None)
            job_vars = job.get("variables") or {}
            top_vars = data.get("variables") or {}
            if match is None or slot is None:
                left.append((smell, loc, "automatic caching covers npm, pip and Gradle jobs only"))
                continue
            _, variable, path, key_file = match
            if variable in job_vars or variable in top_vars or "cache" in job:
                left.append((smell, loc, f"`{variable}` or `cache:` is already set: add its folder to `cache:` yourself"))
                continue
            value = f'{variable}: "$CI_PROJECT_DIR/{path.rstrip("/")}"'
            var_key, var_node = _entry(_entry(root, loc)[1], "variables")
            var_slot = _slot(var_key, var_node) if var_key is not None else None
            if var_key is not None and var_slot is None:
                left.append((smell, loc, "the job's `variables:` cannot be extended safely"))
                continue
            i = slot[1]
            block = [f"{i}cache:", f"{i}  key:", f"{i}    files: [{key_file}]", f"{i}  paths: [{path}]"]
            if var_slot:
                add(var_slot[0], [var_slot[1] + value])
            else:
                block += [f"{i}variables:", f"{i}  {value}"]
            add(slot[0], block)
            applied.append((smell, loc))
        elif smell == "S8":
            job_key, job_node = _entry(root, loc)
            art_key, art_node = _entry(job_node, "artifacts")
            slot = _slot(art_key, art_node) if art_key is not None else None
            if slot is None:
                left.append((smell, loc, "`artifacts:` comes from `default:` or a template, or is in flow style"))
            else:
                add(slot[0], [f"{slot[1]}expire_in: 1 week"])
                applied.append((smell, loc))
    return (insert_lines(text, inserts) if inserts else text), applied, left


def _only_added(old, new):
    """True when `new` is `old` with only keys added (no value changed or removed)."""
    if isinstance(old, dict):
        return isinstance(new, dict) and all(k in new and _only_added(v, new[k]) for k, v in old.items())
    return old == new


def check_gitlab(original, fixed, applied):
    old, new = _load(original), _load(fixed)
    return {"parses": new is not None,
            "only_lines_added": only_inserted(original, fixed),
            "settings_unchanged": new is not None and _only_added(old[0], new[0]),
            "no_deploy_made_cancellable": new is not None and not (_cancellable_deploys(new[0])
                                                                  - _cancellable_deploys(old[0])),
            "smells_gone": new is not None and smells_gone(detect_gitlab(fixed), applied)}


class GitLabCI(Platform):
    key, name, filename, linter = "gitlab", "GitLab CI", ".gitlab-ci.yml", "GitLab CI Lint"

    def detect(self, text):
        return detect_gitlab(text)

    def repair(self, text, timeout=None, **_):
        return repair_gitlab(text, timeout=timeout)

    def check(self, original, fixed, applied):
        return check_gitlab(original, fixed, applied)
