"""GitHub Actions: the unchanged detector (rules.py, with line numbers) and repair engine (repair.py)."""
import os

from ..lines import detect_with_lines
from ..rules import parse
from .base import Platform


def is_workflow(text):
    """True when the text can be analysed as a GitHub Actions workflow: valid YAML whose top level is a mapping with a
    `jobs` key (GitHub rejects a workflow file without one). rules.parse / rules.detect are unchanged."""
    wf = parse(text)
    return wf is not None and "jobs" in wf


class GitHubActions(Platform):
    key, name, filename, linter = "github", "GitHub Actions", "workflow.yml", "actionlint"
    experimental = False

    def detect(self, text):
        return detect_with_lines(text) if is_workflow(text) else None

    def repair(self, text, repo=None, default_branch=None, timeout=None):
        from .. import repair as engine  # imported late: needs ruamel.yaml and actionlint
        fixed, applied = engine.repair(text, repo=repo, default_branch=default_branch, timeout=timeout)
        return fixed, applied, []

    def check(self, original, fixed, applied):
        from .. import repair as engine
        return engine.check(original, fixed, applied)

    def diff(self, original, fixed, name):
        from ..repair import diff
        return diff(original, fixed, name)

    def repaired_path(self, path):
        root, ext = os.path.splitext(path)
        return f"{root}.repaired{ext or '.yml'}"

    def not_analysed(self, text=None):
        if text is not None and parse(text) is not None:
            return ("not analysed: the file has no `jobs:` section, so it is not a GitHub Actions workflow "
                    "(check that the right file was given).")
        return ("not analysed: the file is not valid workflow YAML (syntax error, or the top level "
                "is not a mapping). Fix the file and run again.")
