"""Source line numbers for findings (v1.4). `detect` is unchanged and still returns (smell, location, message);
`detect_with_lines` adds the 1-based line of the YAML key the finding refers to, for editors, SARIF and pull-request
comments. Lines come from PyYAML's composed node tree, so comments, anchors and flow style do not shift them.

Where a finding points:
  S1, S3, S7, S8  the key of the job (location = job key; a job may itself be called "workflow" or "on-...")
  S2              the `pull_request` trigger, else the `on:` key
  S5              the `schedule` trigger, else the `on:` key
  S4, S6          the trigger named in the location (on.push, on.pull_request), else the `on:` key
A finding gets line None when the key cannot be found (for example a malformed file)."""
import yaml

from .rules import detect

JOB_SMELLS = ("S1", "S3", "S7", "S8")
TRIGGER_OF = {"S2": "pull_request", "S5": "schedule"}


def _mapping_get(node, key):
    """(key node, value node) of `key` in a YAML mapping node, or (None, None). The first one wins (as in PyYAML)."""
    if isinstance(node, yaml.MappingNode):
        for k, v in node.value:
            if isinstance(k, yaml.ScalarNode) and k.value == key:
                return k, v
    return None, None


def _trigger_line(on_key, on_value, event):
    """Line of `event` inside an `on:` value of any form (mapping, list, single string), else of the `on:` key."""
    if isinstance(on_value, yaml.MappingNode):
        k, _ = _mapping_get(on_value, event)
        if k is not None:
            return k.start_mark.line + 1
    elif isinstance(on_value, yaml.SequenceNode):
        for item in on_value.value:
            if isinstance(item, yaml.ScalarNode) and item.value == event:
                return item.start_mark.line + 1
    return on_key.start_mark.line + 1


def locate(root, smell, location):
    """1-based line for one finding in a composed document (yaml.compose), or None."""
    if not isinstance(root, yaml.MappingNode):
        return None
    if smell in JOB_SMELLS:
        _, jobs = _mapping_get(root, "jobs")
        k, _ = _mapping_get(jobs, location)
        return k.start_mark.line + 1 if k is not None else None
    on_key, on_value = _mapping_get(root, "on")
    if on_key is None:
        on_key, on_value = _mapping_get(root, "true")      # `true:` written for `on:` (YAML 1.1 reads `on` as true)
    if on_key is None:
        return None
    if smell in TRIGGER_OF:
        return _trigger_line(on_key, on_value, TRIGGER_OF[smell])
    if location.startswith("on."):
        return _trigger_line(on_key, on_value, location[3:])
    return on_key.start_mark.line + 1


def detect_with_lines(text):
    """detect(text) with a fourth element per finding: the 1-based source line, or None."""
    findings = detect(text)
    if not findings:
        return []
    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        root = None
    return [(s, loc, msg, locate(root, s, loc)) for s, loc, msg in findings]
