"""Does the revised version (detector v0.6, repair v0.11) change the S1/S2 inputs of the RQ4 savings study?

This is NOT a re-run of RQ4. RQ4 (rq4_savings.py, experiments_v05/rq4_split_holdout.py) reads the historical
findings of release v1.0 (rq3/findings.csv). This script only compares those inputs with the v0.6/v0.11 findings:
  - the S1/S2 findings of the 20 RQ4 repositories (same set? same count?),
  - S1 findings of these repositories that the v0.11 repair skips,
  - S2 findings of these repositories that v0.6 reports as advisory (explicit `cancel-in-progress: false`),
  - S2 repairs whose outcome changed between the v0.10 and v0.11 runs, inside these repositories.
Run from the project root:  python experiments_v05/rq4_input_stability.py
"""
import csv
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def rows(path):
    with open(os.path.join(ROOT, path), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


rq4 = {r["repo"] for r in rows("rq4/savings.csv")}
old = rows("rq3/findings.csv")                                           # v0.4 / release v1.0 (input of RQ4)
v05 = rows("experiments_v05/results/rq3_v05/findings.csv")
v06 = rows("experiments_v05/results/rq3_v06/findings.csv")
key = lambda r: (r["repo"], r["file"], r["smell"], r["location"])        # noqa: E731
sel = lambda rs: {key(r) for r in rs if r["smell"] in ("S1", "S2") and r["repo"] in rq4}  # noqa: E731

print(f"RQ4 repositories: {len(rq4)}")
a, b = sel(old), sel(v06)
print(f"S1/S2 findings in these repositories: v1.0 {len(a)}, v0.6 {len(b)}; identical sets: {a == b}; "
      f"only in v1.0: {len(a - b)}, only in v0.6: {len(b - a)}")
skipped = [(r["repo"], r["file"]) for r in v06 if r["smell"] == "S1" and r["outcome"] == "skipped" and r["repo"] in rq4]
print(f"S1 findings skipped by repair v0.11 in these repositories: {len(skipped)}")
o5 = {key(r): r["outcome"] for r in v05}
changed = [key(r) for r in v06 if r["smell"] == "S2" and r["repo"] in rq4 and key(r) in o5 and o5[key(r)] != r["outcome"]]
print(f"S2 findings in these repositories whose repair outcome changed between v0.10 and v0.11: {len(changed)}")
s2_all = sum(1 for r in v06 if r["smell"] == "S2" and r["repo"] in rq4)
s2_rep = sum(1 for r in v06 if r["smell"] == "S2" and r["repo"] in rq4 and r["outcome"] == "repaired")
print(f"S2 findings in these repositories: {s2_all}; repaired by v0.11: {s2_rep}; not repaired: {s2_all - s2_rep}")
unrep = {r["repo"] for r in v06 if r["smell"] == "S2" and r["repo"] in rq4 and r["outcome"] != "repaired"}
sav = [r for r in rows("rq4/savings.csv") if r["filter"] == "smells_unchanged" and r["multiplier"] == "1.5"]
mins = sum(float(r["s2_minutes"]) for r in sav if r["repo"] in unrep)
tot = sum(float(r["s2_minutes"]) for r in sav)
print(f"repositories with an unrepaired S2 finding: {sorted(unrep)}; their published S2 minutes: {mins:.1f} of {tot:.1f}")
