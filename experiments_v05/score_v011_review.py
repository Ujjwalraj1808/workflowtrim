"""Score the returned v0.11 human-review sheets (reviewer A, reviewer B, optional adjudication sheet).

Usage:
    python experiments_v05/score_v011_review.py A.xlsx B.xlsx [adjudication.xlsx] [--out DIR]
    python experiments_v05/score_v011_review.py --self-test

The script refuses to produce results from blank, partial or mismatched sheets: a blank package cannot yield a metric.
It never writes into validation/v011_review_package/. Labels: correct, incorrect, unsafe, unresolved.
Reported: per-smell and overall counts, raw agreement, Cohen's kappa, Wilson 95 % intervals of the share judged correct
(unresolved/unsafe counted as not correct and, as a sensitivity bound, unresolved excluded), the rater_info completeness.
Final label per item: reviewers agree -> that label; otherwise the adjudication sheet's final_label must be filled.
"""
import csv
import math
import os
import sys
from collections import Counter, defaultdict

import openpyxl

LABELS = ("correct", "incorrect", "unsafe", "unresolved")


def read_sheet(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["review"]
    rows = list(ws.iter_rows(values_only=True))
    head = list(rows[0])
    out = {}
    for r in rows[1:]:
        d = dict(zip(head, r))
        if d.get("id"):
            out[str(d["id"])] = d
    info = {}
    if "rater_info" in wb.sheetnames:
        for k, v in list(wb["rater_info"].iter_rows(values_only=True))[1:]:
            info[k] = v
    return out, info


def norm(v):
    if v is None:
        return None
    v = str(v).strip().lower()
    return v or None


def kappa(a, b):
    n = len(a)
    if n == 0:
        return None, None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return po, (None if pe == 1 else (po - pe) / (1 - pe))


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def score(a_path, b_path, adj_path=None, manifest=None):
    A, ia = read_sheet(a_path)
    B, ib = read_sheet(b_path)
    if set(A) != set(B):
        raise SystemExit("reviewer sheets do not contain the same item ids")
    ids = sorted(A)
    problems = []
    la = {i: norm(A[i]["label"]) for i in ids}
    lb = {i: norm(B[i]["label"]) for i in ids}
    for who, lab in (("A", la), ("B", lb)):
        blank = [i for i in ids if lab[i] is None]
        bad = [i for i in ids if lab[i] is not None and lab[i] not in LABELS]
        if blank:
            problems.append(f"reviewer {who}: {len(blank)} blank labels")
        if bad:
            problems.append(f"reviewer {who}: invalid labels in {len(bad)} items (e.g. {bad[:3]})")
    if problems:
        raise SystemExit("REFUSING TO SCORE: " + "; ".join(problems))
    final = {}
    disagree = [i for i in ids if la[i] != lb[i]]
    adj = {}
    if adj_path:
        wb = openpyxl.load_workbook(adj_path, data_only=True)
        rows = list(wb["adjudication"].iter_rows(values_only=True))
        head = list(rows[0])
        adj = {str(r[0]): dict(zip(head, r)) for r in rows[1:] if r[0]}
    for i in ids:
        if la[i] == lb[i]:
            final[i] = la[i]
        else:
            f = norm(adj.get(i, {}).get("final_label"))
            final[i] = f if f in LABELS else None
    missing = [i for i in disagree if final[i] is None]
    po, k = kappa([la[i] for i in ids], [lb[i] for i in ids])
    smell = {i: A[i]["smell"] for i in ids}
    res = {"n": len(ids), "agree": po, "kappa": k, "disagreements": len(disagree),
           "disagreements_without_adjudication": len(missing), "per_smell": {}, "rater_info_blank": {}}
    for who, info in (("A", ia), ("B", ib)):
        res["rater_info_blank"][who] = [f for f, v in info.items() if f != "field" and not v]
    groups = defaultdict(list)
    for i in ids:
        groups[smell[i]].append(i)
    groups["ALL"] = ids
    for s, items in sorted(groups.items()):
        fl = [final[i] for i in items if final[i]]
        c = Counter(fl)
        n_final = len(fl)
        row = {"items": len(items), "final_labelled": n_final, **{l: c.get(l, 0) for l in LABELS}}
        row["correct_share_unresolved_and_unsafe_as_not_correct"] = (c["correct"] / n_final) if n_final else None
        row["wilson95"] = wilson(c["correct"], n_final)
        n_ex = n_final - c["unresolved"]
        row["correct_share_unresolved_excluded"] = (c["correct"] / n_ex) if n_ex else None
        row["agree_A_B"] = (sum(la[i] == lb[i] for i in items) / len(items))
        res["per_smell"][s] = row
    return res, missing


def selftest():
    import tempfile
    d = tempfile.mkdtemp()
    base = os.path.join("validation", "v011_review_package")
    out = []
    for n, pattern in (("reviewer_A_sheet.xlsx", 0), ("reviewer_B_sheet.xlsx", 1)):
        wb = openpyxl.load_workbook(os.path.join(base, n))
        ws = wb["review"]
        for idx, r in enumerate(range(2, ws.max_row + 1)):
            ws.cell(r, 8).value = "correct" if (idx + pattern) % 7 else "incorrect"
        p = os.path.join(d, n)
        wb.save(p)
        out.append(p)
    try:
        score(os.path.join(base, "reviewer_A_sheet.xlsx"), os.path.join(base, "reviewer_B_sheet.xlsx"))
        raise AssertionError("blank sheets must be refused")
    except SystemExit as e:
        assert "REFUSING" in str(e)
    res, missing = score(out[0], out[1])
    assert res["n"] == 90 and res["per_smell"]["ALL"]["final_labelled"] == 90 - len(missing)
    print("self-test ok (synthetic labels, not a result): n=%d disagreements=%d" % (res["n"], res["disagreements"]))


def main(argv):
    if "--self-test" in argv:
        return selftest()
    outdir = None
    if "--out" in argv:
        j = argv.index("--out")
        outdir = argv[j + 1]
        argv = argv[:j] + argv[j + 2:]
    paths = [a for a in argv[1:] if not a.startswith("--")]
    if len(paths) < 2:
        raise SystemExit(__doc__)
    res, missing = score(*paths[:3])
    print(f"items {res['n']}  A/B agreement {res['agree']:.3f}  kappa {res['kappa']}  disagreements {res['disagreements']} "
          f"(without adjudicated final label: {len(missing)})")
    for s, r in res["per_smell"].items():
        print(s, r)
    print("rater_info fields still blank:", res["rater_info_blank"])
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "v011_review_summary.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["smell", "items", "final_labelled", *LABELS, "correct_share", "wilson_low", "wilson_high", "agree_A_B"])
            for s, r in res["per_smell"].items():
                lo, hi = r["wilson95"]
                w.writerow([s, r["items"], r["final_labelled"], *[r[l] for l in LABELS],
                            r["correct_share_unresolved_and_unsafe_as_not_correct"], lo, hi, r["agree_A_B"]])
    if missing:
        print("WARNING: disagreements without an adjudicated final label:", missing)


if __name__ == "__main__":
    main(sys.argv)
