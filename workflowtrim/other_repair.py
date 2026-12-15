"""Repairs for GitLab CI and Jenkins (v1.4, experimental). Lines are only ever inserted: nothing in the file is
changed or removed, so comments and formatting stay. Advisory findings are never repaired.

repair_gitlab / repair_jenkins return (fixed text, [(smell, location)] applied, [(smell, location, reason)] left
for a person). check_gitlab / check_jenkins return {check name: passed}.

Repaired: S1 (with your own minutes), S2 (not on anything that looks like a deployment), S3 (GitLab: npm, pip,
Gradle), S8. Left to a person: S4, S6, S7, because a fix can stop jobs from running or break a build.
There is no offline linter for either system: validate a repaired file with GitLab's CI Lint or Jenkins'
declarative linter before using it."""
import difflib
import re

import yaml

from .other_ci import _code_only, _load, _Loader, _resolve, _script, detect_gitlab, detect_jenkins
from .repair import diff as unified

DEPLOY = re.compile(r"deploy|release|publish|rollout|terraform\s+apply|kubectl|helm\s|docker\s+push|"
                    r"\bgit\s+push\b|\binput\b|\block\s*\(", re.I)
BY_HAND = {"S4": "which paths matter is your decision",
           "S6": "a `workflow: rules:` change can stop jobs from running in one of the two pipelines",
           "S7": "a build step may need the history (version numbers, changelogs)"}
CACHES = [  # (command, variable, path, key file)
    (re.compile(r"\bnpm (ci|install)\b"), "npm_config_cache", ".npm/", "package-lock.json"),
    (re.compile(r"\bpip3? install\b"), "PIP_CACHE_DIR", ".cache/pip/", "requirements.txt"),
    (re.compile(r"\bgradlew? "), "GRADLE_USER_HOME", ".gradle/", "gradle/wrapper/gradle-wrapper.properties"),
]


def diff(original, fixed, name):
    """The unified diff of a repair. A last line without a newline (pasted text) would be glued to the next one."""
    return unified(original.rstrip("\r\n") + "\n", fixed.rstrip("\r\n") + "\n", name)


def _eol(text):
    return "\r\n" if "\r\n" in text else "\n"


def _apply(text, inserts):
    """Insert blocks of lines before 0-based line numbers."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += _eol(text)
    for at in sorted(inserts, reverse=True):
        lines[at:at] = [l + _eol(text) for l in inserts[at]]
    return "".join(lines)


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


def _minutes(timeout, job):
    value = timeout.get(job) if isinstance(timeout, dict) else timeout
    return value if isinstance(value, int) and value > 0 else None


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
            minutes, slot = _minutes(timeout, loc), job_slot(loc)
            if minutes is None:
                left.append((smell, loc, "give --timeout or --job-timeout with minutes from your own job history"))
            elif slot is None:
                left.append((smell, loc, "the job is written in flow style or as an alias"))
            else:
                add(slot[0], [f"{slot[1]}timeout: {minutes}m"])
                applied.append((smell, loc))
        elif smell == "S2":
            done = 0
            for name in data:
                if not isinstance(data[name], dict) or str(name).startswith(".") or job_slot(name) is None:
                    continue
                job, _ = _resolve(name, data)
                if "script" not in job or "interruptible" in job:
                    continue
                words = " ".join([str(name), str(job.get("stage", "")), _script(job, data)])
                if "environment" in job or "resource_group" in job or DEPLOY.search(words):
                    continue
                slot = job_slot(name)
                add(slot[0], [f"{slot[1]}interruptible: true"])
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
    return (_apply(text, inserts) if inserts else text), applied, left


def repair_jenkins(text, timeout=None):
    found = detect_jenkins(text)
    if not found:
        return text, [], []
    code = _code_only(text)
    lines = text.splitlines()
    code_lines = code.splitlines()
    left, options = [], []
    start = re.search(r"\bpipeline\s*\{", code)
    for smell, loc, _, _ in found:
        if smell in BY_HAND:
            left.append((smell, loc, BY_HAND[smell]))
        elif not start:
            left.append((smell, loc, "scripted pipeline: only declarative `pipeline { }` files are repaired"))
        elif smell == "S1":
            if _minutes(timeout, None) is None:
                left.append((smell, loc, "give --timeout with minutes from your own build history"))
            else:
                options.append((smell, loc, f"timeout(time: {timeout}, unit: 'MINUTES')"))
        elif smell == "S2":
            if re.search(r"\bdisableConcurrentBuilds\b", code):
                left.append((smell, loc, "add `abortPrevious: true` to your `disableConcurrentBuilds` if safe"))
            elif DEPLOY.search(text):
                left.append((smell, loc, "the file looks like it deploys or waits for input: aborting could break it"))
            else:
                options.append((smell, loc, "disableConcurrentBuilds(abortPrevious: true)"))
        elif smell == "S8":
            options.append((smell, loc, "buildDiscarder(logRotator(artifactNumToKeepStr: '10'))"))
    if not options:
        return text, [], left

    def skip_all(reason):
        return text, [], left + [(s, loc, reason) for s, loc, _ in options]
    # the line that opens pipeline { }, and a pipeline-level options { } (brace depth 1), if any
    depth, block = 0, None
    for m in re.finditer(r"\boptions\s*\{|\{|\}", code[start.end():]):
        found_text = m.group()
        if found_text == "}":
            depth -= 1
            if depth < 0:
                break
        else:
            if found_text.startswith("options") and depth == 0:
                block = start.end() + m.end() - 1
            depth += 1
    brace = block if block is not None else start.end() - 1
    at = code.count("\n", 0, brace)
    if code_lines[at].rstrip() != code_lines[at][: brace - (code.rfind("\n", 0, brace) + 1) + 1]:
        return skip_all("the opening `{` is followed by code on the same line")
    base = re.match(r"\s*", lines[at]).group()
    step = "    "
    for following in lines[at + 1:]:
        indent = re.match(r"\s*", following).group()
        if following.strip() and len(indent) > len(base):
            step = indent[len(base):]
            break
    if block is not None:
        new = [base + step + o for _, _, o in options]
    else:
        new = [base + step + "options {"] + [base + step * 2 + o for _, _, o in options] + [base + step + "}"]
    return _apply(text, {at + 1: new}), [(s, loc) for s, loc, _ in options], left


def _only_inserted(original, fixed):
    ops = difflib.SequenceMatcher(None, original.splitlines(), fixed.splitlines(), autojunk=False).get_opcodes()
    return all(tag in ("equal", "insert") for tag, *_ in ops)


def _only_added(old, new):
    """True when `new` is `old` with only keys added (no value changed or removed)."""
    if isinstance(old, dict):
        return isinstance(new, dict) and all(k in new and _only_added(v, new[k]) for k, v in old.items())
    return old == new


def _gone(found, applied):
    return not {(s, loc) for s, loc, _, _ in found or []} & set(applied)


def check_gitlab(original, fixed, applied):
    old, new = _load(original), _load(fixed)
    return {"parses": new is not None,
            "only_lines_added": _only_inserted(original, fixed),
            "settings_unchanged": new is not None and _only_added(old[0], new[0]),
            "smells_gone": new is not None and _gone(detect_gitlab(fixed), applied)}


def check_jenkins(original, fixed, applied):
    code = _code_only(fixed)
    return {"braces_balanced": code.count("{") == code.count("}"),
            "only_lines_added": _only_inserted(original, fixed),
            "smells_gone": _gone(detect_jenkins(fixed), applied)}
