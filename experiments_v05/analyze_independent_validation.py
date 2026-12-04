"""Analyse the COMPLETED sheet of the independent rater. Runs only on real human labels.

Usage (from the project root):
  python experiments_v05/analyze_independent_validation.py <completed_rater_response_sheet.xlsx> [author_fresh_labels.csv]

author_fresh_labels.csv (optional): item_id,label with Yes/No/Uncertain, labels of one author for the fresh S3/S4 block.
Outputs (validation/results/): summary.md and CSV tables. Nothing here fabricates labels: an item the rater left
empty is reported as missing and the script stops if more than 5 % are missing.

What it computes
  1. Agreement of rater C with annotators A and B (Cohen kappa, Gwet AC1, raw agreement) and Fleiss kappa (A, B, C).
  2. Calibration: how often C contradicts an A = B consensus (exact 95 % upper bound), to detect a bias shared by A and B.
  3. Disputed items: majority of A, B, C (author-resolved label, C alone, and the unresolved items shown as bounds).
  4. Precision per smell over all 400 labelled findings under (a) the author-resolved labels (as published),
     (b) majority labels for the disputed items, (c) bounds if rater-Uncertain items count as true / false positive.
  5. Recall of the v0.4 detector with majority labels for the disputed cells.
  6. The fresh S3/S4 block: precision of detector v0.5 findings and advisory findings (Wilson 95 %), C alone and, if given,
     agreement of C with an author.
"""
import os
import sys

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from agreement import (clopper_pearson_upper, cohen_kappa, fleiss_kappa, gwet_ac1, majority,  # noqa: E402
                       raw_agreement, wilson)

SMELLS = [f"S{i}" for i in range(1, 9)]
OUT = os.environ.get("VALIDATION_OUT", os.path.join(ROOT, "validation", "results"))
MAP_P = {"Yes": "TP", "No": "FP", "Uncertain": "U"}
MAP_R = {"Yes": "Y", "No": "N", "Uncertain": "U"}


def norm(v, mapping):
    v = str(v).strip().capitalize() if pd.notna(v) else ""
    return mapping.get(v)


def md(df):
    """Markdown table without the optional `tabulate` dependency."""
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(map(str, r)) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def fmt(x):
    return "n/a" if x is None else f"{x:.2f}"


def main(sheet_path, author_fresh=None):
    os.makedirs(OUT, exist_ok=True)
    key = pd.read_csv(os.path.join(ROOT, "validation", "PRIVATE_answer_key", "answer_key.csv"), keep_default_na=False)
    P = pd.read_excel(sheet_path, sheet_name="precision")
    R = pd.read_excel(sheet_path, sheet_name="recall")
    F = pd.read_excel(sheet_path, sheet_name="fresh_s3_s4")
    P["C"] = [norm(v, MAP_P) for v in P.iloc[:, 7]]
    F["C"] = [norm(v, MAP_P) for v in F.iloc[:, 7]]
    missing = int(P.C.isna().sum() + F.C.isna().sum())
    total = len(P) + len(F)
    for i, s in enumerate(SMELLS):
        R[s] = [norm(v, MAP_R) for v in R.iloc[:, 2 + i]]
    missing += int(R[SMELLS].isna().sum().sum())
    total += len(R) * 8
    print(f"missing answers: {missing} of {total}")
    if missing > 0.05 * total:
        raise SystemExit("More than 5 % of the answers are missing: ask the rater to complete the sheet.")
    out = []
    kp = key[key.sheet == "precision"].set_index("item_id")
    P = P.set_index("item_id").join(kp[["block", "orig_id", "smell", "label_A", "label_B", "label_resolved"]], rsuffix="_k")
    P = P[P.C.notna()]

    # ---------------------------------------------------------------- 1. agreement (precision findings, C not Uncertain)
    D = P[P.C != "U"]
    out.append("## 1. Agreement on the 149 findings (items where C answered Yes/No)\n")
    out.append(f"C answered Uncertain on {int((P.C == 'U').sum())} of {len(P)} findings.\n")
    out.append("| Pair | n | raw agreement | Cohen kappa | Gwet AC1 |\n|---|---|---|---|---|")
    for name, a, b in (("C vs A", D.C, D.label_A), ("C vs B", D.C, D.label_B), ("A vs B (same items)", D.label_A, D.label_B)):
        out.append(f"| {name} | {len(D)} | {raw_agreement(list(a), list(b)):.2f} | {fmt(cohen_kappa(list(a), list(b)))} | {fmt(gwet_ac1(list(a), list(b)))} |")
    out.append(f"\nFleiss kappa (A, B, C): {fmt(fleiss_kappa(list(zip(D.label_A, D.label_B, D.C))))}\n")

    # ---------------------------------------------------------------- 2. calibration
    cal = D[D.block == "precision_calibration"]
    k = int((cal.C != cal.label_A).sum())
    out.append("## 2. Calibration: C against the A = B consensus\n")
    out.append(f"C contradicts the consensus on {k} of {len(cal)} agreed findings "
               f"(95 % upper bound {100 * clopper_pearson_upper(k, len(cal)):.1f} %). "
               "A rate well above 5 % indicates a bias shared by the two authors.\n")

    # ---------------------------------------------------------------- 3. disputed items
    dis = P[P.block == "precision_disputed"].copy()
    dis["majority"] = [majority([a, b, c]) if c != "U" else None for a, b, c in zip(dis.label_A, dis.label_B, dis.C)]
    out.append("## 3. Disputed findings (A and B disagreed)\n")
    out.append(f"Items {len(dis)}; C agrees with A on {int((dis.C == dis.label_A).sum())}, with B on {int((dis.C == dis.label_B).sum())}, "
               f"Uncertain on {int((dis.C == 'U').sum())}. Author-resolved label equalled C on "
               f"{int((dis.C == dis.label_resolved).sum())} items.\n")

    # ---------------------------------------------------------------- 4. precision per smell over all 400 findings
    A_all = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_A.xlsx"), sheet_name="precision")
    B_all = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_B.xlsx"), sheet_name="precision")
    res = pd.read_csv(os.path.join(ROOT, "rq2", "resolved.csv"))
    rmap = {(r.id, r.smell): r.label for r in res.itertuples()}
    kp_orig = kp.reset_index().set_index("orig_id")
    rows = []
    for s in SMELLS:
        a = A_all[A_all.smell == s]
        b = B_all.set_index("id").loc[a.id]
        tp_auth = tp_maj = lo = hi = n = 0
        for (_, ra), lb in zip(a.iterrows(), b.label):
            n += 1
            auth = rmap.get((ra.id, s), ra.label)
            tp_auth += auth == "TP"
            if ra.label == lb:
                lab = ra.label
                tp_maj += lab == "TP"; lo += lab == "TP"; hi += lab == "TP"
            else:
                item = kp_orig.loc[ra.id, "item_id"]
                c = P.loc[item, "C"] if item in P.index else "U"
                m = majority([ra.label, lb, c]) if c != "U" else None
                tp_maj += m == "TP"
                lo += m == "TP"          # lower bound: unresolved counts as FP
                hi += (m == "TP") or m is None  # upper bound: unresolved counts as TP
        rows.append({"smell": s, "n": n, "TP_author_resolved": tp_auth, "precision_author": round(tp_auth / n, 2),
                     "TP_majority": tp_maj, "precision_majority": round(tp_maj / n, 2),
                     "precision_lower_bound": round(lo / n, 2), "precision_upper_bound": round(hi / n, 2)})
    T = pd.DataFrame(rows)
    tot = {"smell": "All", "n": int(T.n.sum()), "TP_author_resolved": int(T.TP_author_resolved.sum()), "TP_majority": int(T.TP_majority.sum())}
    tot["precision_author"] = round(tot["TP_author_resolved"] / tot["n"], 2)
    tot["precision_majority"] = round(tot["TP_majority"] / tot["n"], 2)
    T = pd.concat([T, pd.DataFrame([tot])], ignore_index=True)
    T.to_csv(os.path.join(OUT, "precision_by_smell.csv"), index=False)
    out.append("## 4. Detector v0.4 precision per smell (400 labelled findings)\n")
    out.append(md(T) + "\n")

    # ---------------------------------------------------------------- 5. recall
    kr = key[key.sheet == "recall"].set_index("item_id")
    R = R.set_index("item_id").join(kr[["block", "orig_id"]])
    tool = pd.read_csv(os.path.join(ROOT, "rq2", "tool_recall.csv")).set_index("id")
    rA = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_A.xlsx"), sheet_name="recall").set_index("id")
    rB = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_B.xlsx"), sheet_name="recall").set_index("id")
    found = present = 0
    for fid in rA.index:
        for s in SMELLS:
            a, b = rA.loc[fid, s], rB.loc[fid, s]
            if a == b:
                lab = a
            else:
                item = [i for i, o in kr.orig_id.items() if o == fid]
                c = R.loc[item[0], s] if item and item[0] in R.index else "U"
                lab = majority([a, b, c]) if c != "U" else rmap.get((fid, s), a)
            if lab == "Y":
                present += 1
                found += tool.loc[fid, s] == "Y"
    out.append("## 5. Detector v0.4 recall with majority labels for disputed cells\n")
    out.append(f"{found} of {present} present smell instances found = {found / present:.2f} (published, author-resolved: 155/156 = 0.99).\n")

    # ---------------------------------------------------------------- 6. fresh S3/S4
    kf = key[key.sheet == "fresh_s3_s4"].set_index("item_id")
    F = F.set_index("item_id").join(kf[["block", "smell"]], rsuffix="_k")
    out.append("## 6. Fresh sample, detector v0.5 (unseen files), rater C only\n")
    out.append("| Smell | Block | n | Yes | No | Uncertain | precision (Yes / (Yes + No)) | Wilson 95 % |\n|---|---|---|---|---|---|---|---|")
    for (s, blk), g in F.groupby(["smell_k", "block"]):
        y, nn, u = int((g.C == "TP").sum()), int((g.C == "FP").sum()), int((g.C == "U").sum())
        lo_, hi_ = wilson(y, y + nn)
        out.append(f"| {s} | {blk} | {len(g)} | {y} | {nn} | {u} | {y / (y + nn):.2f} | [{lo_:.2f}, {hi_:.2f}] |")
    if author_fresh:
        AF = pd.read_csv(author_fresh).set_index("item_id")
        j = F.join(AF.label.map(MAP_P).rename("author"), how="inner")
        j = j[(j.C != "U") & (j.author != "U")]
        out.append(f"\nAuthor vs C on {len(j)} fresh items: raw agreement {raw_agreement(list(j.C), list(j.author)):.2f}, "
                   f"kappa {fmt(cohen_kappa(list(j.C), list(j.author)))}, AC1 {fmt(gwet_ac1(list(j.C), list(j.author)))}\n")
    path = os.path.join(OUT, "summary.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Independent validation: results\n\n" + "\n".join(out))
    print("\n".join(out))
    print(f"\nwritten: {path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
