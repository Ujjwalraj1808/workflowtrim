"""The interface of a CI system and the helpers the adapters share."""
import difflib
import os
import re
from dataclasses import dataclass, field

from ..rules import is_advisory

DEPLOY = re.compile(r"deploy|release|publish|rollout|terraform\s+apply|kubectl|helm\s|docker\s+push|"
                    r"\bgit\s+push\b|\binput\b|\block\s*\(", re.I)
BY_HAND = {"S4": "which paths matter is your decision",
           "S6": "a `workflow: rules:` change can stop jobs from running in one of the two pipelines",
           "S7": "a build step may need the history (version numbers, changelogs)"}


@dataclass
class Outcome:
    fixed: str
    applied: list                                    # [(smell, location)]
    left: list = field(default_factory=list)         # [(smell, location, reason)] not repaired automatically
    checks: dict = field(default_factory=dict)       # {check name: passed}; empty when nothing was applied

    @property
    def ok(self):
        return all(self.checks.values())


class Platform:
    """One CI system. An adapter gives key, name, filename and implements detect, repair and check."""
    key = name = filename = linter = ""
    experimental = True

    def detect(self, text):
        """[(smell, location, message, line)], or None when the text is not a file of this system."""
        raise NotImplementedError

    def repair(self, text, **options):
        """(fixed text, applied, left to a person)."""
        raise NotImplementedError

    def check(self, original, fixed, applied):
        """{check name: passed}."""
        raise NotImplementedError

    def results(self, name, text, repo=None):
        """Findings of one file as dicts (the form the command line prints and SARIF reads), or None."""
        found = self.detect(text)
        if found is None:
            return None
        return [{"repo": repo, "file": name, "smell": s, "location": loc, "message": msg,
                 "advisory": is_advisory(msg), "line": line} for s, loc, msg, line in found]

    def fix(self, text, **options):
        fixed, applied, left = self.repair(text, **options)
        return Outcome(fixed, applied, left, self.check(text, fixed, applied) if applied else {})

    def diff(self, original, fixed, name):
        """The unified diff of a repair. A last line without a newline (pasted text) would be glued to the next."""
        from ..repair import diff  # imported late: needs ruamel.yaml and actionlint
        return diff(original.rstrip("\r\n") + "\n", fixed.rstrip("\r\n") + "\n", name)

    def repaired_path(self, path):
        """Where --write saves: <name>.repaired<ext>, next to the original."""
        root, ext = os.path.splitext(path)
        return f"{root}.repaired{ext}" if ext else f"{path}.repaired"

    def not_analysed(self, text=None):
        return f"not analysed: this does not look like a {self.name} file"


def insert_lines(text, inserts):
    """text with blocks of lines inserted before the given 0-based line numbers; line endings are kept."""
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += eol
    for at in sorted(inserts, reverse=True):
        lines[at:at] = [line + eol for line in inserts[at]]
    return "".join(lines)


def only_inserted(original, fixed):
    ops = difflib.SequenceMatcher(None, original.splitlines(), fixed.splitlines(), autojunk=False).get_opcodes()
    return all(tag in ("equal", "insert") for tag, *_ in ops)


def smells_gone(found, applied):
    return not {(s, loc) for s, loc, _, _ in found or []} & set(applied)


def minutes_for(timeout, job):
    """The S1 timeout of a job from one number or a {job: minutes} mapping, else None."""
    value = timeout.get(job) if isinstance(timeout, dict) else timeout
    return value if isinstance(value, int) and value > 0 else None
