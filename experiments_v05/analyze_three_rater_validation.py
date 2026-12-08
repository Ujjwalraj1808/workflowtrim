"""Analyse the three completed rater sheets and the 94-row adjudication file (v1.3 final).

Usage (from the project root):
  python experiments_v05/analyze_three_rater_validation.py

Inputs (read only, SHA-256 of every input is written to the summary):
  validation/completed_rater_responses/*.xlsx       three completed sheets (precision 149, recall 42 files x 8, fresh 100)
  validation/returned/final_adjudication.csv        94 non-unanimous items: 79 Final, 15 Unresolved
  validation/PRIVATE_answer_key/answer_key.csv      anonymous id -> original item, authors' labels A, B, resolved
  rq2/tool_recall.csv, rq2/resolved.csv             tool output and the published author-resolved labels
Outputs (validation/results/, never overwrites an input):
  summary.md, agreement.csv, precision_by_smell.csv, recall_subset.csv, fresh_precision.csv, consensus_labels.csv

Label policy (no label is invented):
  * an item on which the three raters agree keeps that label (Yes / No / Uncertain);
  * a non-unanimous item takes the adjudicated final label (Yes / No / Unresolved) from final_adjudication.csv;
  * Unresolved and unanimous-Uncertain items are never forced to Yes or No: results are shown as a lower bound
    (they count against the detector) and an upper bound (they count for it).
Rater mapping (from the rater_info sheets and the adjudication file): Rater_1 = "Rater_1", Rater_2 = "Rater_2", Rater_3 = "Rater_3".
This analysis does NOT establish rater independence: see audit_evidence/ and docs/VALIDATION_STATUS.md.
"""
import hashlib
import itertools
import os
import sys

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from agreement import cohen_kappa, fleiss_kappa, gwet_ac1, raw_agreement, wilson  # noqa: E402

VAL = os.path.join(ROOT, "validation")
OUT = os.environ.get("VALIDATION_OUT", os.path.join(VAL, "results"))
SHEETS = {  # rater name -> completed workbook (names as stored; do not rename the originals)
    "Rater_1": "by Rater_1 rater_response_sheet_completed (1).xlsx",
    "Rater_2": "rater_response_sheet.xlsx",
    "Rater_3": "rater_response_sheet_completed.xlsx",
}
RATERS = list(SHEETS)
SMELLS = [f"S{i}" for i in range(1, 9)]
LAB = {"yes": "Yes", "no": "No", "uncertain": "Uncertain"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def lab(v):
    return LAB.get(str(v).strip().lower()) if pd.notna(v) else None


def md(df):
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(map(str, r)) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def load():
    raters = {}
    for name, fn in SHEETS.items():
        path = os.path.join(VAL, "completed_rater_responses", fn)
        x = pd.ExcelFile(path)
        P = x.parse("precision").set_index("item_id")
        F = x.parse("fresh_s3_s4").set_index("item_id")
        R = x.parse("recall").set_index("item_id")
        raters[name] = {
            "precision": P.iloc[:, 6].map(lab),
            "fresh": F.iloc[:, 6].map(lab),
            "recall": pd.DataFrame({s: R.iloc[:, 1 + i].map(lab) for i, s in enumerate(SMELLS)}),
        }
    return raters


def pair_stats(name, a, b):
    """Agreement of two raters; Yes/No items only for kappa / AC1, raw agreement over all items."""
    a, b = list(a), list(b)
    both = [(x, y) for x, y in zip(a, b) if x != "Uncertain" and y != "Uncertain"]
    xs, ys = [p[0] for p in both], [p[1] for p in both]
    kap, ac1 = (cohen_kappa(xs, ys), gwet_ac1(xs, ys)) if both else (None, None)
    return {"block": name, "n_items": len(a), "n_yes_no_both": len(both), "raw_agreement_all": round(raw_agreement(a, b), 3),
            "raw_agreement_yes_no": round(raw_agreement(xs, ys), 3) if both else None,
            "cohen_kappa": None if kap is None else round(kap, 3), "gwet_ac1": None if ac1 is None else round(ac1, 3)}


def main():
    os.makedirs(OUT, exist_ok=True)
    raters = load()
    key = pd.read_csv(os.path.join(VAL, "PRIVATE_answer_key", "answer_key.csv"), keep_default_na=False)
    ADJ_FILE = os.environ.get("ADJUDICATION_FILE", os.path.join(VAL, "returned", "final_adjudication.csv"))
    adj = pd.read_csv(ADJ_FILE, keep_default_na=False)
    out = ["# Three-rater validation: analysis (v1.3 final)\n",
           "Status: the raters' independence, the adjudicator's identity and a documented joint approval are NOT established "
           "(see `audit_evidence/phase1_validation_checksums/PHASE1_FINDINGS_REGISTER.md`). The numbers below describe the "
           "labels in the files; they are not claimed to be independent validation.\n",
           "## Inputs (SHA-256)\n", "| file | sha256 |", "|---|---|"]
    for fn in list(SHEETS.values()):
        out.append(f"| completed_rater_responses/{fn} | `{sha256(os.path.join(VAL, 'completed_rater_responses', fn))}` |")
    for rel in (os.path.relpath(ADJ_FILE, VAL).replace("\\", "/"), "PRIVATE_answer_key/answer_key.csv"):
        out.append(f"| {rel} | `{sha256(os.path.join(VAL, *rel.split('/')))}` |")
    out.append("")

    # ---------------------------------------------------------------- consensus labels
    adj_final = {}
    for r in adj.itertuples():
        adj_final[(r.review_area, r.item_id, r.smell if r.review_area == "Recall" else "")] = r.final_resolution_label

    def consensus(area, item, votes, smell=""):
        if len(set(votes)) == 1:
            return votes[0], "unanimous"
        fin = adj_final.get((area, item, smell if area == "Recall" else ""))
        if fin is None:
            return "Unresolved", "missing_adjudication"
        return fin, "adjudicated"

    rows = []
    prec = {n: raters[n]["precision"] for n in RATERS}
    fresh = {n: raters[n]["fresh"] for n in RATERS}
    P_cons, F_cons = {}, {}
    for item in prec[RATERS[0]].index:
        votes = [prec[n][item] for n in RATERS]
        P_cons[item] = consensus("Precision", item, votes)
        rows.append({"area": "precision", "item_id": item, "smell": "", "Rater_1": votes[0], "Rater_2": votes[1], "Rater_3": votes[2],
                     "consensus": P_cons[item][0], "basis": P_cons[item][1]})
    for item in fresh[RATERS[0]].index:
        votes = [fresh[n][item] for n in RATERS]
        F_cons[item] = consensus("Fresh S3/S4", item, votes)
        rows.append({"area": "fresh", "item_id": item, "smell": "", "Rater_1": votes[0], "Rater_2": votes[1], "Rater_3": votes[2],
                     "consensus": F_cons[item][0], "basis": F_cons[item][1]})
    R_cons = {}
    for item in raters[RATERS[0]]["recall"].index:
        for s in SMELLS:
            votes = [raters[n]["recall"].loc[item, s] for n in RATERS]
            R_cons[(item, s)] = consensus("Recall", item, votes, s)
            rows.append({"area": "recall", "item_id": item, "smell": s, "Rater_1": votes[0], "Rater_2": votes[1], "Rater_3": votes[2],
                         "consensus": R_cons[(item, s)][0], "basis": R_cons[(item, s)][1]})
    C = pd.DataFrame(rows)
    C.to_csv(os.path.join(OUT, "consensus_labels.csv"), index=False)

    out.append("## 1. Coverage and consensus basis\n")
    cov = C.groupby(["area", "basis"]).size().unstack(fill_value=0)
    cov["items"] = cov.sum(axis=1)
    cov.insert(0, "area", cov.index)
    out.append(md(cov.reset_index(drop=True)) + "\n")
    miss = int(C[C.basis == "missing_adjudication"].shape[0])
    out.append(f"Non-unanimous items with no adjudication row: {miss}. Unresolved consensus items: "
               f"{int((C.consensus == 'Unresolved').sum())} (adjudicated Unresolved) and "
               f"{int(((C.consensus == 'Uncertain') & (C.basis == 'unanimous')).sum())} unanimous-Uncertain.\n")

    # ---------------------------------------------------------------- agreement
    ag = []
    for block, getter in (("precision (149)", lambda n: list(prec[n])), ("fresh S3/S4 (100)", lambda n: list(fresh[n])),
                          ("recall cells (336)", lambda n: [raters[n]["recall"].loc[i, s] for i in raters[n]["recall"].index for s in SMELLS])):
        for a, b in itertools.combinations(RATERS, 2):
            ag.append({"pair": f"{a} vs {b}", **pair_stats(block, getter(a), getter(b))})
        votes = list(zip(*[getter(n) for n in RATERS]))
        fk = fleiss_kappa(votes)
        ag.append({"pair": "Fleiss (3 raters, 3 labels)", "block": block, "n_items": len(votes), "n_yes_no_both": None,
                   "raw_agreement_all": round(sum(len(set(v)) == 1 for v in votes) / len(votes), 3), "raw_agreement_yes_no": None,
                   "cohen_kappa": None if fk is None else round(fk, 3), "gwet_ac1": None})
    A = pd.DataFrame(ag)
    A.to_csv(os.path.join(OUT, "agreement.csv"), index=False)
    out.append("## 2. Inter-rater agreement\n")
    out.append("Raw agreement over all items; kappa / AC1 over items where both raters answered Yes or No. For the Fleiss row, "
               "`raw_agreement_all` is the share of unanimous items and the kappa column holds Fleiss' kappa.\n")
    out.append(md(A) + "\n")

    # ---------------------------------------------------------------- precision per smell (400 findings)
    kp = key[key.sheet == "precision"].set_index("orig_id")
    A_all = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_A.xlsx"), sheet_name="precision")
    B_all = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_B.xlsx"), sheet_name="precision").set_index("id")
    res = pd.read_csv(os.path.join(ROOT, "rq2", "resolved.csv"))
    rmap = {(r.id, r.smell): r.label for r in res.itertuples()}
    prow = []
    changed = []
    for s in SMELLS:
        sub = A_all[A_all.smell == s]
        n = tp_pub = lo = hi = rerated = 0
        for r in sub.itertuples():
            n += 1
            pub = rmap.get((r.id, s), r.label)
            tp_pub += pub == "TP"
            if r.id in kp.index:
                rerated += 1
                c = P_cons[kp.loc[r.id, "item_id"]][0]
                lo += c == "Yes"
                hi += c in ("Yes", "Unresolved", "Uncertain")
                # in the answer key "TP" corresponds to the finding being a true smell (rater label Yes)
                if (c == "Yes") != (pub == "TP") and c in ("Yes", "No"):
                    changed.append((r.id, s, pub, c))
            else:
                lo += B_all.loc[r.id, "label"] == r.label == "TP"
                hi += B_all.loc[r.id, "label"] == r.label == "TP"
        prow.append({"smell": s, "n": n, "re_rated_by_3_raters": rerated, "TP_published": tp_pub, "precision_published": round(tp_pub / n, 2),
                     "TP_consensus_lower": lo, "precision_consensus_lower": round(lo / n, 2),
                     "TP_consensus_upper": hi, "precision_consensus_upper": round(hi / n, 2)})
    T = pd.DataFrame(prow)
    tot = {"smell": "All", "n": int(T.n.sum()), "re_rated_by_3_raters": int(T.re_rated_by_3_raters.sum()),
           "TP_published": int(T.TP_published.sum()), "TP_consensus_lower": int(T.TP_consensus_lower.sum()),
           "TP_consensus_upper": int(T.TP_consensus_upper.sum())}
    for k in ("published", "consensus_lower", "consensus_upper"):
        tot[f"precision_{k}"] = round(tot[f"TP_{k}"] / tot["n"], 2)
    T = pd.concat([T, pd.DataFrame([tot])], ignore_index=True)
    T.to_csv(os.path.join(OUT, "precision_by_smell.csv"), index=False)
    out.append("## 3. Detector v0.4 precision per smell, 400 labelled findings\n")
    out.append("The 149 re-rated findings take the three-rater consensus; the other 251 keep their A = B label (both authors agreed "
               "and the rater sheets did not cover them). Lower bound: Unresolved / Uncertain count as false positives; upper bound: "
               "as true positives. `precision_published` is the author-resolved value of the v1.0 paper.\n")
    out.append(md(T) + "\n")
    out.append(f"Re-rated findings whose consensus differs from the published label (Yes/No consensus only): {len(changed)}.\n")

    # ---------------------------------------------------------------- recall on the 42 re-rated files
    tool = pd.read_csv(os.path.join(ROOT, "rq2", "tool_recall.csv")).set_index("id")
    kr = key[key.sheet == "recall"].set_index("item_id")
    pub_present = pub_found = lo_p = lo_f = hi_p = hi_f = 0
    for item in kr.index:
        orig = kr.loc[item, "orig_id"]
        resolved = kr.loc[item, "label_resolved"]
        for i, s in enumerate(SMELLS):
            if resolved[i] == "Y":
                pub_present += 1
                pub_found += tool.loc[orig, s] == "Y"
            c = R_cons[(item, s)][0]
            found = tool.loc[orig, s] == "Y"
            if c == "Yes":
                lo_p += 1
                lo_f += found
            if c in ("Yes", "Unresolved", "Uncertain"):
                hi_p += 1
                hi_f += found
    RC = pd.DataFrame([
        {"basis": "published author-resolved (42 files)", "present": pub_present, "found": pub_found, "recall": round(pub_found / pub_present, 3)},
        {"basis": "consensus, Unresolved/Uncertain = absent", "present": lo_p, "found": lo_f, "recall": round(lo_f / lo_p, 3)},
        {"basis": "consensus, Unresolved/Uncertain = present", "present": hi_p, "found": hi_f, "recall": round(hi_f / hi_p, 3)}])
    RC.to_csv(os.path.join(OUT, "recall_subset.csv"), index=False)
    out.append("## 4. Detector v0.4 recall on the 42 re-rated recall files\n")
    out.append(md(RC) + "\n")

    # ---------------------------------------------------------------- fresh sample
    kf = key[key.sheet == "fresh_s3_s4"].set_index("item_id")
    frows = []
    for (s, blk), g in kf.groupby(["smell", "block"]):
        cons = [F_cons[i][0] for i in g.index]
        y, nn, u = cons.count("Yes"), cons.count("No"), sum(c not in ("Yes", "No") for c in cons)
        lo_w, hi_w = wilson(y, y + nn)
        frows.append({"smell": s, "block": blk, "n": len(g), "Yes": y, "No": nn, "Unresolved_or_Uncertain": u,
                      "precision_yes_no_only": round(y / (y + nn), 2) if y + nn else None,
                      "wilson_lo": round(lo_w, 2), "wilson_hi": round(hi_w, 2),
                      "lower_bound": round(y / len(g), 2), "upper_bound": round((y + u) / len(g), 2)})
    FR = pd.DataFrame(frows)
    FR.to_csv(os.path.join(OUT, "fresh_precision.csv"), index=False)
    out.append("## 5. Fresh S3/S4 sample (detector v0.5 on unseen files), consensus labels\n")
    out.append("`precision_yes_no_only` ignores Unresolved/Uncertain items; lower / upper bound count them as false / true positives. "
               "Detector rules v0.5/v0.6 were tuned on the RQ2 sample, so only this block is out-of-sample evidence.\n")
    out.append(md(FR) + "\n")

    # ---------------------------------------------------------------- sensitivity to the evidence-based proposals
    prop_path = os.path.join(VAL, "unresolved_items_investigation", "proposed_labels.csv")
    if os.path.exists(prop_path):
        prop = pd.read_csv(prop_path, encoding="utf-8-sig")
        prop = {r.item_id: r.proposed_label_from_evidence for r in prop.itertuples() if r.proposed_label_from_evidence in ("Yes", "No")}

        def headline(Pc, Rc, Fc):
            tp_lo = tp_hi = 0
            for s in SMELLS:
                for r in A_all[A_all.smell == s].itertuples():
                    if r.id in kp.index:
                        c = Pc[kp.loc[r.id, "item_id"]][0]
                        tp_lo += c == "Yes"
                        tp_hi += c in ("Yes", "Unresolved", "Uncertain")
                    else:
                        agreed = B_all.loc[r.id, "label"] == r.label == "TP"
                        tp_lo += agreed
                        tp_hi += agreed
            pl = ph = fl = fh = 0
            for item in kr.index:
                orig = kr.loc[item, "orig_id"]
                for s in SMELLS:
                    c, found = Rc[(item, s)][0], tool.loc[orig, s] == "Y"
                    pl += c == "Yes"
                    fl += (c == "Yes") and found
                    ph += c in ("Yes", "Unresolved", "Uncertain")
                    fh += (c in ("Yes", "Unresolved", "Uncertain")) and found
            res_ = {"precision_400_lower": round(tp_lo / 400, 3), "precision_400_upper": round(tp_hi / 400, 3),
                    "recall_42_lower": round(fl / pl, 3), "recall_42_upper": round(fh / ph, 3)}
            for (s, blk), g in kf.groupby(["smell", "block"]):
                cons = [Fc[i][0] for i in g.index]
                y, nn = cons.count("Yes"), cons.count("No")
                res_[f"fresh_{s}_{blk}_yes_no"] = round(y / (y + nn), 3) if y + nn else None
                res_[f"fresh_{s}_{blk}_lower"] = round(y / len(g), 3)
                res_[f"fresh_{s}_{blk}_upper"] = round((len(g) - nn) / len(g), 3)
            return res_

        def apply(cons_map, label_of):
            return {k: ((prop[label_of(k)], "evidence_proposal") if v[0] == "Unresolved" and label_of(k) in prop else v) for k, v in cons_map.items()}

        base = headline(P_cons, R_cons, F_cons)
        alt = headline(apply(P_cons, lambda k: k), apply(R_cons, lambda k: k[0]), apply(F_cons, lambda k: k))
        S = pd.DataFrame({"metric": list(base), "adjudicated_only": list(base.values()), "if_13_proposals_approved": [alt[k] for k in base]})
        S.to_csv(os.path.join(OUT, "sensitivity_evidence_proposals.csv"), index=False)
        out.append("## 6. Sensitivity: if the evidence-based proposals for the Unresolved items were approved\n")
        out.append("`validation/unresolved_items_investigation/proposed_labels.csv` proposes labels for 13 of the 15 Unresolved items. "
                   "They are NOT applied to any label; this table only shows how the headline numbers would move.\n")
        out.append(md(S) + "\n")

    # ---------------------------------------------------------------- overrides
    non_un = C[(C.basis == "adjudicated")]
    over = 0
    for r in non_un.itertuples():
        votes = [r.Rater_1, r.Rater_2, r.Rater_3]
        top = max(set(votes), key=votes.count)
        if votes.count(top) == 2 and r.consensus in ("Yes", "No") and r.consensus != top:
            over += 1
    out.append("## 7. Adjudication versus rater majority\n")
    out.append(f"Final adjudicated labels that overrule a 2-vs-1 rater majority: {over} of {int((non_un.consensus.isin(['Yes', 'No'])).sum())} "
               "Yes/No adjudications. No rule for these overrides is documented in the project (see audit E14).\n")
    path = os.path.join(OUT, "summary.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))
    print("\n".join(out))
    print(f"\nwritten: {path}")


if __name__ == "__main__":
    main()
