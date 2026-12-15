"""GitHub Actions: the unchanged detector (rules.py, with line numbers) and repair engine (repair.py)."""
import os

from ..lines import detect_with_lines
from ..rules import parse
from .base import Platform


class GitHubActions(Platform):
    key, name, filename, linter = "github", "GitHub Actions", "workflow.yml", "actionlint"
    experimental = False

    def detect(self, text):
        return None if parse(text) is None else detect_with_lines(text)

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

    def not_analysed(self):
        return ("not analysed: the file is not valid workflow YAML (syntax error, or the top level "
                "is not a mapping). Fix the file and run again.")
