"""Run the ORIGINAL gha-ci-detector 0.0.3 check functions for the four mapped smells (#10 S1, #5 S2, #16 S4, #1 S5)
on the 100 RQ2 recall files. The tool's run_all() cannot be used: its first check (#14, yamllint formatting) raises
TypeError on every file because the embedded config string parses with `rules: None`."""
import contextlib
import csv
import io
import os
import sys

import gha_ci_detector.smell_detector as sd
from gha_ci_detector.Workflow import Workflow

root, out = sys.argv[1], sys.argv[2]
CHECKS = {"S1": ("10", sd.action_should_have_timeout), "S2": ("5", sd.stop_workflows_for_old_commit),
          "S4": ("16", sd.running_ci_when_nothing_changed), "S5": ("1", sd.scheduled_workflows_on_forks)}
rows = []
for r in csv.DictReader(open(os.path.join(root, "rq2", "tool_recall.csv"), encoding="utf-8")):
    text = open(os.path.join(root, "rq2", "files", r["repo"].replace("/", "__") + "__" + r["file"]), encoding="utf-8", errors="replace").read()
    row = {"id": r["id"], "error": ""}
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            wf = Workflow(text, r["file"])
    except Exception as e:
        wf, row["error"] = None, f"parse {type(e).__name__}: {e}"[:120]
    for s, (num, fn) in CHECKS.items():
        hit = "N"
        if wf is not None and wf.yaml is not None:
            try:
                before = set(wf.smells)
                with contextlib.redirect_stdout(io.StringIO()):
                    fn(wf)
                hit = "Y" if any(x.split(".")[0] == num for x in wf.smells - before) else "N"
            except Exception as e:
                row["error"] += f"{s} {type(e).__name__}: {str(e)[:60]}; "
        elif wf is not None:
            row["error"] = "yaml did not parse"
        row[s] = hit
    rows.append(row)
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["id", "S1", "S2", "S4", "S5", "error"])
    w.writeheader()
    w.writerows(rows)
print(len(rows), "files,", sum(1 for x in rows if x["error"]), "with errors")
