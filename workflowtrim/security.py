"""Security rules for GitHub Actions workflows (v1.4), opt-in with --security. They are separate from the eight
waste smells, are not part of the WorkflowTrim study, and are never repaired automatically.

SEC1  an action or reusable workflow not pinned to a full commit SHA (advisory for actions/* and github/*)
SEC2  `pull_request_target` checking out the pull request's code (advisory: the trigger alone)
SEC3  `permissions: write-all` (advisory: no `permissions:` set at all)
SEC4  text an outsider controls (title, body, branch name, ...) expanded inside a script"""
import re

import yaml

from .rules import ADVISORY

SECURITY = {
    "SEC1": ("Unpinned action", "A tag or branch can be moved to other code; a full commit SHA cannot."),
    "SEC2": ("Unsafe pull_request_target", "The pull request's code runs with the repository's secrets and write token."),
    "SEC3": ("Broad token permissions", "The workflow token can do more than the jobs need."),
    "SEC4": ("Script injection", "Untrusted text is pasted into a script before it runs, so it can run commands."),
}
FIRST_PARTY = ("actions/", "github/")
PINNED = re.compile(r"@([0-9a-f]{40}|[0-9a-f]{64})$|@sha256:[0-9a-f]{64}$")
PR_HEAD = re.compile(r"github\.event\.pull_request\.head\.|github\.head_ref|refs/pull/")
UNTRUSTED = re.compile(r"\$\{\{[^}]*(github\.head_ref|github\.event\.(issue|pull_request|comment|review|discussion|"
                       r"head_commit)[\w.\[\]*]*\.(title|body|message|head\.ref|head\.label|ref|label)\b)[^}]*\}\}")


def _items(node):
    """{key: (key node, value node)} of a mapping node; {} for anything else."""
    if not isinstance(node, yaml.MappingNode):
        return {}
    return {k.value: (k, v) for k, v in node.value if isinstance(k, yaml.ScalarNode)}


def _value(entries, key):
    return entries[key][1].value if key in entries and isinstance(entries[key][1], yaml.ScalarNode) else ""


def _triggers(on):
    if isinstance(on, yaml.ScalarNode):
        return {on.value}
    if isinstance(on, yaml.SequenceNode):
        return {n.value for n in on.value if isinstance(n, yaml.ScalarNode)}
    return set(_items(on))


def detect_security(text):
    """[(rule, location, message, line)] of one workflow; [] when the text is not workflow YAML."""
    try:
        root = _items(yaml.compose(text, Loader=yaml.SafeLoader))
    except yaml.YAMLError:
        return []
    if "jobs" not in root:
        return []
    on_key, on_value = root.get("on") or root.get("true") or (None, None)
    target = on_value is not None and "pull_request_target" in _triggers(on_value)
    out, checked_out = [], False

    def add(rule, location, message, key, advisory=False):
        out.append((rule, location, (ADVISORY if advisory else "") + message, key.start_mark.line + 1))

    def uses(entries, location):
        ref = _value(entries, "uses")
        if not ref or ref.startswith("./") or PINNED.search(ref):
            return
        add("SEC1", location, f"`{ref}` is not pinned to a commit SHA", entries["uses"][0],
            advisory=ref.startswith(FIRST_PARTY))

    def permissions(entries, location):
        if _value(entries, "permissions") == "write-all":
            add("SEC3", location, "`permissions: write-all` gives the token every write permission",
                entries["permissions"][0])

    permissions(root, "workflow")
    jobs = _items(root["jobs"][1])
    declared = []
    for name, (_, job_node) in jobs.items():
        job = _items(job_node)
        declared.append("permissions" in job)
        permissions(job, name)
        uses(job, name)
        steps = job["steps"][1].value if "steps" in job and isinstance(job["steps"][1], yaml.SequenceNode) else []
        for step_node in steps:
            step = _items(step_node)
            uses(step, name)
            with_ = _items(step["with"][1]) if "with" in step else {}
            if target and _value(step, "uses").startswith("actions/checkout@") and PR_HEAD.search(
                    _value(with_, "ref") + " " + _value(with_, "repository")):
                checked_out = True
                add("SEC2", name, "checks out the pull request's code in a `pull_request_target` workflow",
                    step["uses"][0])
            for entries, key in ((step, "run"), (with_, "script")):
                found = UNTRUSTED.search(_value(entries, key))
                if found:
                    add("SEC4", name, f"`{found.group(1)}` is expanded inside a script; pass it through `env:`",
                        entries[key][0])
    if target and not checked_out:
        add("SEC2", "workflow", "`pull_request_target` has secrets and a write token: do not run PR code in it",
            on_key, advisory=True)
    if "permissions" not in root and declared and not all(declared):
        add("SEC3", "workflow", "no `permissions:`: the token gets the repository's default rights",
            root["jobs"][0], advisory=True)
    return sorted(out, key=lambda f: (f[0], f[3]))
