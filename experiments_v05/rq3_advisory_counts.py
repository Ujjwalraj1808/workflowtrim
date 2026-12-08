"""Counts findings and advisory findings per smell of the current detector on the RQ3 snapshot files.

Run from the project root:  python experiments_v05/rq3_advisory_counts.py
Reads  rq3/files/*.yml (the 10 Oct 2026 snapshot, unchanged), writes
       experiments_v05/results/rq3_v06/advisory_counts.csv   (smell, findings, advisory)
The detector version is written as a comment in the first line. The manuscript validator reads this file.
"""
import csv
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from workflowtrim.rules import RULES_VERSION, detect, is_advisory  # noqa: E402

SNAP = os.path.join(ROOT, "rq3", "files")
OUT = os.path.join(ROOT, "experiments_v05", "results", "rq3_v06", "advisory_counts.csv")

counts = {}
for name in sorted(os.listdir(SNAP)):
    with open(os.path.join(SNAP, name), encoding="utf-8", errors="replace") as fh:
        for smell, _loc, msg in detect(fh.read()):
            c = counts.setdefault(smell, [0, 0])
            c[0] += 1
            c[1] += int(is_advisory(msg))

with open(OUT, "w", newline="", encoding="utf-8") as fh:
    fh.write(f"# detector rules v{RULES_VERSION}; snapshot rq3/files ({len(os.listdir(SNAP))} files)\n")
    w = csv.writer(fh)
    w.writerow(["smell", "findings", "advisory"])
    for smell in sorted(counts):
        w.writerow([smell, *counts[smell]])
print({k: tuple(v) for k, v in sorted(counts.items())}, "total", sum(v[0] for v in counts.values()),
      "advisory", sum(v[1] for v in counts.values()))
