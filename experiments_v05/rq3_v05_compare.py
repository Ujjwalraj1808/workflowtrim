"""Compare the ORIGINAL RQ3 evaluation (detector v0.4 / repair v0.8, rq3/) with the new run (detector v0.5 /
repair v0.10, experiments_v05/results/rq3_v05/). Both use the same 9,128 snapshot files of 10 Oct 2026.

Reports AUTOMATED correctness only. Human-verified correctness of the new version does not exist yet: the 60-item
review package (experiments_v05/results/rq3_v05/review_60.xlsx) still has to be labelled by an independent rater and an
author. The old 83.3 % (100 of 120) describes repair v0.8 only.

Run from the project root:  python experiments_v05/rq3_v05_compare.py
"""
import os
import sys
from collections import Counter

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from workflowtrim.rules import detect, is_advisory  # noqa: E402

NEW = os.path.join(ROOT, "experiments_v05", "results", "rq3_v05")
SM = [f"S{i}" for i in range(1, 9)]


def main():
    old_f = pd.read_csv(os.path.join(ROOT, "rq3", "findings.csv"), keep_default_na=False)
    old_r = pd.read_csv(os.path.join(ROOT, "rq3", "repairs.csv"))
    new_f = pd.read_csv(os.path.join(NEW, "findings.csv"), keep_default_na=False)
    new_r = pd.read_csv(os.path.join(NEW, "repairs.csv"))

    # advisory split of the v0.5 findings (messages are not stored in findings.csv)
    adv = Counter()
    tot = Counter()
    snap = os.path.join(ROOT, "rq3", "files")
    for name in sorted(os.listdir(snap)):
        if name.endswith(".zip"):
            continue
        with open(os.path.join(snap, name), encoding="utf-8", errors="replace") as fh:
            for s, _, msg in detect(fh.read()):
                tot[s] += 1
                adv[s] += is_advisory(msg)
    rows = []
    for s in SM:
        o = old_f[old_f.smell == s]
        n = new_f[new_f.smell == s]
        rows.append({"smell": s, "v0.4 findings": len(o), "v0.5 findings": int(tot[s]),
                     "v0.5 of which advisory": int(adv[s]), "v0.5 firm findings": int(tot[s] - adv[s]),
                     "v0.4 repaired": int((o.outcome == "repaired").sum()), "v0.10 repaired": int((n.outcome == "repaired").sum()),
                     "v0.10 skipped": int((n.outcome == "skipped").sum())})
    t = pd.DataFrame(rows)
    t.loc[len(t)] = ["All"] + [int(t[c].sum()) for c in t.columns[1:]]
    t.to_csv(os.path.join(ROOT, "experiments_v05", "results", "rq3_v04_vs_v05_findings.csv"), index=False)
    print("Findings and repairs, detector v0.4 / repair v0.8 (published) vs detector v0.5 / repair v0.10")
    print(t.to_string(index=False))

    checks = ["parses", "smells_removed", "steps_unchanged", "no_new_actionlint_errors"]
    print("\nAutomated checks, scope 'all' (files repaired for all smells together)")
    for name, r in (("v0.8 (published)", old_r), ("v0.10 (new)", new_r)):
        a = r[r.scope == "all"]
        extra = ["idempotent", "no_new_smells"]
        res = {c: f"{int(a[c].sum())}/{len(a)}" for c in checks + extra}
        only = int((a.unrelated_lines_removed == 0).sum())
        print(f"  {name}: files {len(a)}; " + "; ".join(f"{k} {v}" for k, v in res.items()) + f"; only repair lines {only}/{len(a)}")
    print("\nAutomated correctness is NOT human-verified correctness: the checks use the same parser and detector that "
          "produced the repair. Human-verified correctness of v0.10 is pending (60-item review).")


if __name__ == "__main__":
    main()
