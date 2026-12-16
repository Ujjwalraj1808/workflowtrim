"""SARIF 2.1.0 output (v1.4), the format GitHub code scanning and many editors read.

One rule per smell (S1..S8). A finding is a result with level "warning", or "note" when it is advisory; its location
is the workflow file and the line of the job or trigger key (workflowtrim.lines). File paths are written relative to
the repository root with forward slashes, which is what GitHub needs to show a finding on the file."""
import os
import pathlib

from . import __version__
from .rules import ADVISORY, RULES_VERSION
from .security import SECURITY

TOOL_URI = "https://github.com/Ujjwalraj1808/workflowtrim"
SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"

SMELLS = {                               # names and reasons as in the README smell catalogue
    "S1": ("Missing job timeout", "A hung job runs for up to 360 minutes (GitHub default)."),
    "S2": ("No PR run cancellation", "Superseded pull-request runs keep executing after newer commits are pushed."),
    "S3": ("Missing dependency cache", "Dependencies are downloaded and installed from scratch on every run."),
    "S4": ("No path filtering", "The full pipeline runs even for documentation-only changes."),
    "S5": ("Unguarded scheduled run on forks", "Scheduled jobs run on forks that enable scheduled workflows."),
    "S6": ("Duplicate triggers", "push and pull_request both fire for the same commit."),
    "S7": ("Unnecessary full clone", "fetch-depth: 0 downloads the entire git history."),
    "S8": ("Over-long artifact retention (storage)", "Artifacts are stored for 90 days by default; this wastes "
                                                     "storage, not compute minutes."),
}


def _uri(path, base):
    """Repository-relative path with '/' for a path inside `base`, else an absolute file:// URI."""
    full = os.path.abspath(path)
    rel = os.path.relpath(full, base) if os.path.splitdrive(full)[0].lower() == os.path.splitdrive(base)[0].lower() else None
    if rel is None or rel == ".." or rel.startswith(".." + os.sep):
        return pathlib.Path(full).as_uri()
    return rel.replace(os.sep, "/")


def to_sarif(results, remote=False, base=None):
    """SARIF log (a dict) for findings as made by the CLI (dicts with file, smell, location, message, advisory,
    line). remote=True: `file` is a bare file name from .github/workflows of the scanned repository.
    base: folder that paths are made relative to (default: the current folder, usually the repository root)."""
    base = os.path.abspath(base or os.getcwd())
    catalogue = dict(SMELLS)
    if any(r["smell"] in SECURITY for r in results):          # security rules only when --security found some
        catalogue.update(SECURITY)
    order = list(catalogue)
    rules = [{"id": sid, "name": name.title().replace(" ", "").replace("(", "").replace(")", ""),
              "shortDescription": {"text": name}, "fullDescription": {"text": desc},
              "helpUri": f"{TOOL_URI}#{'security-rules' if sid in SECURITY else 'smell-catalogue'}",
              "defaultConfiguration": {"level": "warning"}} for sid, (name, desc) in catalogue.items()]
    out = []
    for r in results:
        uri = f".github/workflows/{r['file']}" if remote else _uri(r["file"], base)
        message = r["message"][len(ADVISORY):] if r["advisory"] else r["message"]
        out.append({
            "ruleId": r["smell"], "ruleIndex": order.index(r["smell"]),
            "level": "note" if r["advisory"] else "warning",
            "message": {"text": f"{r['location']}: {message}"},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri},
                                                "region": {"startLine": r["line"] or 1}}}],
            "properties": {"location": r["location"], "advisory": r["advisory"]},
        })
    return {"$schema": SCHEMA, "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "WorkflowTrim", "informationUri": TOOL_URI,
                                          "semanticVersion": __version__.replace(".dev0", "-dev"), "version": f"rules {RULES_VERSION}",
                                          "rules": rules}},
                      "results": out}]}
