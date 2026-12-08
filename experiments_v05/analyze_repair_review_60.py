"""Agreement of the two 60-repair reviews (author and external reviewer) of repair v0.10 (v1.3 final).

Usage (project root):  python experiments_v05/analyze_repair_review_60.py
Reads (read only): validation/repair_review_60/author_repair_review_60_completed.xlsx and
external_rater_repair_review_60_completed.xlsx. Writes validation/results/repair_review_60_agreement.csv and
repair_review_60_by_smell.csv.

The reviewed sample is the repair v0.10 sample (experiments_v05/results/rq3_v05). It is NOT a review of repair v0.11
(see docs/status/VALIDATION_STATUS.md). The reviewers' identities and independence are not documented.
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from agreement import cohen_kappa, raw_agreement  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
D = os.path.join(ROOT, "validation", "repair_review_60")
OUT = os.environ.get("VALIDATION_OUT", os.path.join(ROOT, "validation", "results"))
LABELS = ("correct", "incorrect", "unsure")


def load(name):
    df = pd.read_excel(os.path.join(D, name), sheet_name="review").set_index("id")
    df["label"] = df["label"].astype(str).str.strip().str.lower()
    bad = sorted(set(df["label"]) - set(LABELS))
    if bad:
        raise SystemExit(f"unexpected labels in {name}: {bad}")
    return df


def main():
    os.makedirs(OUT, exist_ok=True)
    a = load("author_repair_review_60_completed.xlsx")
    b = load("external_rater_repair_review_60_completed.xlsx")
    if list(a.index) != list(b.index) or len(a) != 60:
        raise SystemExit("the two reviews do not cover the same 60 ids")
    la, lb = list(a["label"]), list(b["label"])
    rows = [{"metric": "items", "value": len(a)},
            {"metric": "raw_agreement_items", "value": sum(x == y for x, y in zip(la, lb))},
            {"metric": "raw_agreement", "value": round(raw_agreement(la, lb), 3)},
            {"metric": "cohen_kappa", "value": round(cohen_kappa(la, lb), 3)}]
    for lab in LABELS:
        rows += [{"metric": f"author_{lab}", "value": la.count(lab)}, {"metric": f"external_{lab}", "value": lb.count(lab)}]
    both_incorrect = [i for i in a.index if a.loc[i, "label"] == b.loc[i, "label"] == "incorrect"]
    rows.append({"metric": "both_incorrect_ids", "value": ";".join(map(str, both_incorrect))})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "repair_review_60_agreement.csv"), index=False)

    by = []
    for s, g in a.groupby("smell"):
        ids = list(g.index)
        by.append({"smell": s, "n": len(ids), "agree": sum(a.loc[i, "label"] == b.loc[i, "label"] for i in ids),
                   "author_labels": {k: int(v) for k, v in a.loc[ids, "label"].value_counts().items()},
                   "external_labels": {k: int(v) for k, v in b.loc[ids, "label"].value_counts().items()}})
    pd.DataFrame(by).to_csv(os.path.join(OUT, "repair_review_60_by_smell.csv"), index=False)
    for r in rows:
        print(r["metric"], r["value"])
    for r in by:
        print(r)


if __name__ == "__main__":
    main()
