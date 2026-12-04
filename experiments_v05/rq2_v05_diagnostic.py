"""RQ2 development-set diagnostic of detector rules v0.5 against the ORIGINAL author labels.

IMPORTANT: the rule changes of v0.5 were motivated by false positives seen in exactly this sample, so the
numbers below are a post-hoc diagnostic on development data. They are NOT an accuracy estimate of v0.5; that
needs the fresh sample (experiments_v05/rq2_fresh_sample.py) labelled by an independent person.

Reads rq2/ (unchanged), writes experiments_v05/results/rq2_v05_diagnostic.csv and prints a summary.
Run from the project root:  python experiments_v05/rq2_v05_diagnostic.py
"""
import os
import sys

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from workflowtrim.rules import detect, is_advisory  # noqa: E402

SMELLS = [f"S{i}" for i in range(1, 9)]
OUT = os.path.join(ROOT, "experiments_v05", "results")
os.makedirs(OUT, exist_ok=True)


def snapshot(local_file):
    with open(os.path.join(ROOT, local_file.replace("\\", os.sep)), encoding="utf-8", errors="replace") as f:
        return f.read()


def main():
    A = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_A.xlsx"), sheet_name=None)
    resolved = pd.read_csv(os.path.join(ROOT, "rq2", "resolved.csv"))
    rmap = {(r.id, r.smell): r.label for r in resolved.itertuples()}
    rows = []
    # ---- precision sheet: is the original finding still reported by v0.5 (as finding / advisory / not at all)?
    prec = A["precision"]
    prec_b = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_B.xlsx"), sheet_name="precision").set_index("id")
    for r in prec.itertuples():
        label = rmap.get((r.id, r.smell), r.label if r.label == prec_b.loc[r.id, "label"] else r.label)
        label = rmap.get((r.id, r.smell), label)
        found = [f for f in detect(snapshot(r.local_file)) if f[0] == r.smell and f[1] == r.location]
        status = "not_reported" if not found else ("advisory" if all(is_advisory(f[2]) for f in found) else "finding")
        rows.append({"sheet": "precision", "id": r.id, "smell": r.smell, "label_resolved": label, "v05": status})
    P = pd.DataFrame(rows)
    # ---- recall sheet: v0.5 vs resolved presence labels at file level
    rec = A["recall"]
    out2 = []
    for r in rec.itertuples():
        text = snapshot(r.local_file)
        pred = {}
        for sid, _, msg in detect(text):
            pred[sid] = "finding" if not is_advisory(msg) else pred.get(sid, "advisory")
            if not is_advisory(msg):
                pred[sid] = "finding"
        for s in SMELLS:
            label = rmap.get((r.id, s), getattr(r, s))
            out2.append({"sheet": "recall", "id": r.id, "smell": s, "label_resolved": label, "v05": pred.get(s, "not_reported")})
    R = pd.DataFrame(out2)
    pd.concat([P, R]).to_csv(os.path.join(OUT, "rq2_v05_diagnostic.csv"), index=False)

    print("=== Precision sheet: what happens to the 400 labelled v0.4 findings under v0.5 ===")
    print("(TP = author-resolved true positive; FP = false positive)")
    t = P.groupby(["smell", "label_resolved", "v05"]).size().unstack(fill_value=0)
    print(t.to_string())
    print("\n=== Per smell: v0.4 FP removed vs v0.4 TP lost (not_reported) or demoted to advisory ===")
    for s in SMELLS:
        d = P[P.smell == s]
        fp = d[d.label_resolved == "FP"]
        tp = d[d.label_resolved == "TP"]
        print(f"{s}: FP {len(fp)} -> removed {int((fp.v05 == 'not_reported').sum())}, advisory {int((fp.v05 == 'advisory').sum())}, "
              f"still finding {int((fp.v05 == 'finding').sum())} | TP {len(tp)} -> lost {int((tp.v05 == 'not_reported').sum())}, "
              f"advisory {int((tp.v05 == 'advisory').sum())}, still finding {int((tp.v05 == 'finding').sum())}")
    print("\n=== Recall sheet (100 files): v0.5 'finding' vs resolved presence label ===")
    for s in SMELLS:
        d = R[R.smell == s]
        g = d.label_resolved == "Y"
        p = d.v05 == "finding"
        pa = d.v05.isin(["finding", "advisory"])
        tp, fp, fn = int((g & p).sum()), int((~g & p).sum()), int((g & ~p).sum())
        print(f"{s}: present {int(g.sum())} | finding-only TP {tp} FP {fp} FN {fn} | "
              f"finding+advisory FN {int((g & ~pa).sum())}")


if __name__ == "__main__":
    main()
