"""Build the package for the INDEPENDENT rater (not a co-author) and the authors' private answer key.

Rater package (give this folder to the rater):   validation/package_for_rater/
Private key (authors only, never share):         validation/PRIVATE_answer_key/

Blocks (random order, anonymous ids, seed 2028; no human label is created by this script):
  precision_disputed     all 89 precision findings on which annotators A and B disagreed
  precision_calibration  60 of the 311 findings on which they agreed (8 each for S1-S4, 7 each for S5-S8)
  recall_disputed        all 27 recall files with at least one A/B disagreement
  recall_calibration     15 of the other 73 recall files
  fresh_s3_s4            100 NEW findings of detector v0.5 (50 S3, 50 S4: 35 findings + 15 advisory) in files that
                         are not part of the first RQ2 sample, to measure the corrected rules on unseen data
The first four blocks are the 191 items of the audit plan (149 findings + 42 files). The fifth block is separate.

Run from the project root:  python experiments_v05/build_validation_package.py
"""
import csv
import os
import random
import shutil
import sys

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from workflowtrim.rules import detect, is_advisory  # noqa: E402

SEED = 2028
FRESH_SEED = 2029
SMELLS = [f"S{i}" for i in range(1, 9)]
NAMES = {"S1": "Missing job timeout", "S2": "No cancellation of superseded pull-request runs",
         "S3": "Missing dependency cache", "S4": "No path filtering", "S5": "Unguarded scheduled run on forks",
         "S6": "Duplicate triggers (push + pull_request)", "S7": "Unnecessary full clone",
         "S8": "Over-long artifact retention"}
QUESTION = {
    "S1": "Does this job run steps on a runner without any timeout-minutes (so a hung job could run up to 360 minutes)?",
    "S2": "Does this workflow run on pull_request and nothing cancels superseded runs (no cancelling concurrency)?",
    "S3": "Does this job download or install dependencies and cache nothing (no actions/cache, no cache input, no default caching)?",
    "S4": "Does this push/pull_request trigger lack a paths/paths-ignore filter in a workflow whose work is pointless for docs-only changes?",
    "S5": "Does this scheduled workflow lack a condition that stops it from running in forks?",
    "S6": "Are both push and pull_request enabled with push not limited, so one commit runs the workflow twice?",
    "S7": "Does actions/checkout use fetch-depth: 0 although nothing in the job needs the full history?",
    "S8": "Are artifacts kept more than 30 days (no retention-days means 90) although nobody clearly needs them that long?",
}
PKG = os.path.join(ROOT, "validation", "package_for_rater")
KEY = os.path.join(ROOT, "validation", "PRIVATE_answer_key")


def read(path):
    with open(os.path.join(ROOT, path.replace("\\", os.sep)), encoding="utf-8", errors="replace") as f:
        return f.read()


def guidelines():
    """The definitions of ANNOTATION.md (preconditions and definitions only), without any author-process text."""
    text = read("ANNOTATION.md")
    start = text.index("## First check the precondition")
    end = text.index("## After labelling")
    return text[start:end].strip()


def sheet_style(ws, widths):
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = "A2"
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")


def main():
    rng = random.Random(SEED)
    for d in (PKG, KEY):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    os.makedirs(os.path.join(PKG, "workflows"))

    # ---------------------------------------------------------------- original labels (kept in the private key only)
    resolved = pd.read_csv(os.path.join(ROOT, "rq2", "resolved.csv"))
    rmap = {(r.id, r.smell): r.label for r in resolved.itertuples()}
    A = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_A.xlsx"), sheet_name=None)
    B = pd.read_excel(os.path.join(ROOT, "rq2", "annotator_B.xlsx"), sheet_name=None)
    prec = A["precision"].merge(B["precision"][["id", "label"]], on="id", suffixes=("_A", "_B"))
    prec["label_resolved"] = [rmap.get((i, s), a) for i, s, a in zip(prec.id, prec.smell, prec.label_A)]
    prec["disputed"] = prec.label_A != prec.label_B
    recA, recB = A["recall"].set_index("id"), B["recall"].set_index("id")
    rec_disputed_ids = sorted({i for i in recA.index for s in SMELLS if recA.loc[i, s] != recB.loc[i, s]})
    rec_agreed_ids = [i for i in recA.index if i not in rec_disputed_ids]

    # ---------------------------------------------------------------- sampling
    agreed = prec[~prec.disputed]
    calib = []
    for k, s in enumerate(SMELLS):
        pool = sorted(agreed[agreed.smell == s].id)
        calib += rng.sample(pool, min(8 if k < 4 else 7, len(pool)))
    prec_items = [(r, "precision_disputed" if r.disputed else "precision_calibration")
                  for r in prec.itertuples() if r.disputed or r.id in set(calib)]
    rec_calib = sorted(rng.sample(rec_agreed_ids, 15))
    rec_items = [(i, "recall_disputed") for i in rec_disputed_ids] + [(i, "recall_calibration") for i in rec_calib]
    assert len(prec_items) == 149 and len(rec_items) == 42, (len(prec_items), len(rec_items))

    # ---------------------------------------------------------------- anonymised workflow copies
    code = {}

    def file_code(local_file):
        if local_file not in code:
            code[local_file] = f"F{len(code) + 1:04d}"
        return code[local_file]

    order = list(range(len(prec_items) + len(rec_items)))
    rng.shuffle(order)
    ids = [f"I{n + 1:03d}" for n in order]                           # random anonymous ids
    pairs = list(zip(ids, [("p", x) for x in prec_items] + [("r", x) for x in rec_items]))
    pairs.sort(key=lambda t: t[0])

    prec_rows, rec_rows, key_rows = [], [], []
    for item_id, (kind, x) in pairs:
        if kind == "p":
            r, block = x
            fc = file_code(r.local_file)
            prec_rows.append([item_id, r.smell, NAMES[r.smell], r.location, r.message, QUESTION[r.smell], f"workflows/{fc}.yml", "", ""])
            key_rows.append({"item_id": item_id, "sheet": "precision", "block": block, "orig_id": r.id, "smell": r.smell,
                             "repo": r.repo, "file": r.file, "location": r.location, "label_A": r.label_A,
                             "label_B": r.label_B, "label_resolved": r.label_resolved, "workflow": f"{fc}.yml"})
            shutil.copyfile(os.path.join(ROOT, r.local_file.replace("\\", os.sep)), os.path.join(PKG, "workflows", f"{fc}.yml"))
        else:
            i, block = x
            row = recA.loc[i]
            fc = file_code(row["local_file"])
            rec_rows.append([item_id, f"workflows/{fc}.yml"] + [""] * 8 + [""])
            key_rows.append({"item_id": item_id, "sheet": "recall", "block": block, "orig_id": i, "smell": "S1-S8",
                             "repo": row["repo"], "file": row["file"], "location": "",
                             "label_A": "".join(recA.loc[i, s] for s in SMELLS), "label_B": "".join(recB.loc[i, s] for s in SMELLS),
                             "label_resolved": "".join(rmap.get((i, s), recA.loc[i, s]) for s in SMELLS), "workflow": f"{fc}.yml"})
            shutil.copyfile(os.path.join(ROOT, row["local_file"].replace("\\", os.sep)), os.path.join(PKG, "workflows", f"{fc}.yml"))

    # ---------------------------------------------------------------- fresh S3/S4 sample (detector v0.5, unseen files)
    used_files = set(os.path.basename(f.replace("\\", "/")) for f in A["precision"].local_file) | \
        set(os.path.basename(f.replace("\\", "/")) for f in A["recall"].local_file)
    frs = random.Random(FRESH_SEED)
    snap_dir = os.path.join(ROOT, "rq3", "files")
    pool = {"S3": [], "S4": [], "S4adv": []}
    for name in sorted(os.listdir(snap_dir)):
        if name in used_files or name.endswith(".zip"):
            continue
        text = read(os.path.join("rq3", "files", name))
        for s, loc, msg in detect(text):
            if s == "S3":
                pool["S3"].append((name, s, loc, msg))
            elif s == "S4":
                pool["S4adv" if is_advisory(msg) else "S4"].append((name, s, loc, msg))
    fresh = frs.sample(pool["S3"], 50) + frs.sample(pool["S4"], 35) + frs.sample(pool["S4adv"], 15)
    frs.shuffle(fresh)
    fresh_rows = []
    for n, (name, s, loc, msg) in enumerate(fresh, 1):
        item_id = f"N{n:03d}"
        fc = f"G{n:04d}"
        shutil.copyfile(os.path.join(snap_dir, name), os.path.join(PKG, "workflows", f"{fc}.yml"))
        fresh_rows.append([item_id, s, NAMES[s], loc, msg.replace("advisory: ", ""), QUESTION[s], f"workflows/{fc}.yml", "", ""])
        key_rows.append({"item_id": item_id, "sheet": "fresh_s3_s4", "block": "fresh_advisory" if is_advisory(msg) else "fresh_finding",
                         "orig_id": "", "smell": s, "repo": name.split("__")[0] + "/" + name.split("__")[1],
                         "file": name.split("__", 2)[2], "location": loc, "label_A": "", "label_B": "", "label_resolved": "",
                         "workflow": f"{fc}.yml"})

    # ---------------------------------------------------------------- response workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "precision"
    ws.append(["item_id", "smell", "smell_name", "location (job / trigger)", "finding", "question", "workflow_file",
               "your_label (Yes/No/Uncertain)", "reason (required for No and Uncertain)"])
    for r in prec_rows:
        ws.append(r)
    sheet_style(ws, [8, 7, 26, 22, 42, 60, 22, 18, 50])
    ws2 = wb.create_sheet("recall")
    ws2.append(["item_id", "workflow_file"] + [f"{s} present? (Yes/No/Uncertain)" for s in SMELLS] + ["notes"])
    for r in rec_rows:
        ws2.append(r)
    sheet_style(ws2, [8, 22] + [14] * 8 + [40])
    ws3 = wb.create_sheet("fresh_s3_s4")
    ws3.append(["item_id", "smell", "smell_name", "location (job / trigger)", "finding", "question", "workflow_file",
                "your_label (Yes/No/Uncertain)", "reason (required for No and Uncertain)"])
    for r in fresh_rows:
        ws3.append(r)
    sheet_style(ws3, [8, 7, 26, 22, 42, 60, 22, 18, 50])
    for w, rng_ in ((ws, f"H2:H{ws.max_row}"), (ws2, f"C2:J{ws2.max_row}"), (ws3, f"H2:H{ws3.max_row}")):
        d = DataValidation(type="list", formula1='"Yes,No,Uncertain"', allow_blank=True)
        w.add_data_validation(d)
        d.add(rng_)
    wb.save(os.path.join(PKG, "rater_response_sheet.xlsx"))

    # ---------------------------------------------------------------- text files
    with open(os.path.join(PKG, "annotation_guidelines.md"), "w", encoding="utf-8") as f:
        f.write("# Annotation guidelines (definitions of the eight smells)\n\n"
                "Use only what the workflow file shows. Repository settings you cannot see are ignored "
                "(mention them in the reason). Answer **Yes** when the smell is really present by the definition, "
                "**No** when it is not, **Uncertain** when you cannot decide from the file.\n\n" + guidelines() + "\n")
    with open(os.path.join(PKG, "README_FOR_RATER.md"), "w", encoding="utf-8") as f:
        f.write(RATER_README)
    with open(os.path.join(KEY, "answer_key.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(key_rows[0]))
        w.writeheader()
        w.writerows(key_rows)
    with open(os.path.join(KEY, "README_PRIVATE.md"), "w", encoding="utf-8") as f:
        f.write("# PRIVATE: authors only\n\nThis folder holds the anonymous-id to original-item map and the authors' "
                "labels (A, B, resolved). Do NOT give it to the independent rater and do not open it before the "
                "rater has returned the completed sheet. Analysis: `python experiments_v05/analyze_independent_validation.py "
                "<completed_rater_sheet.xlsx>`.\n")
    print(f"precision items {len(prec_rows)} (disputed {sum(1 for _, b in prec_items if b == 'precision_disputed')}, "
          f"calibration {sum(1 for _, b in prec_items if b == 'precision_calibration')}); recall files {len(rec_rows)}; "
          f"fresh S3/S4 items {len(fresh_rows)}; workflow files {len(os.listdir(os.path.join(PKG, 'workflows')))}")
    print({k: len(v) for k, v in pool.items()}, "candidate pool sizes (fresh sample drawn from unseen RQ3 snapshot files)")


RATER_README = """# Independent rating task: GitHub Actions workflow smells

Thank you. You do not need to know anything about the tool or its code.

## What you receive
* `rater_response_sheet.xlsx`: three sheets to fill in (`precision`, `recall`, `fresh_s3_s4`).
* `workflows/`: the workflow YAML files (anonymised names `F0001.yml`, `G0001.yml`).
* `annotation_guidelines.md`: the definition of each smell. Read it first (about 15 minutes).

## What to do
1. **Sheet `precision`** (149 findings). Each row names a smell and where it was reported. Open the file named in
   `workflow_file`, look at the place in `location`, read the `question`, and answer in `your_label`:
   * **Yes**: the smell is really there by the definition and nothing in the file prevents the waste.
   * **No**: the precondition is missing, or the file shows the behaviour is intended or already prevented.
   * **Uncertain**: you cannot decide from the file (write what is missing in `reason`).
2. **Sheet `recall`** (42 files). For each file answer Yes / No / Uncertain for **each of the eight smells S1-S8**
   (is the smell present anywhere in the file?). Judge from the YAML only.
3. **Sheet `fresh_s3_s4`** (100 findings). Same as `precision`.
4. Write one short sentence in `reason` for every **No** and **Uncertain**.

## Rules
* Work alone. Do not discuss items with the authors or other raters until you have returned the sheet.
* Do not search for the repositories, maintainers, commits or issues. Use only the file you are given.
* Do not use an AI assistant to produce labels. Your own judgement is the whole point.
* Spend at most about 3 minutes per item; mark Uncertain rather than guessing.
* Do not change the item ids or the order of rows.

## Time
About 10 to 11 hours in total (149 findings x 1.5 min, 42 files x 3 min, 100 findings x 1.5 min, plus reading).
You may split the work over several days. Return the completed `rater_response_sheet.xlsx` to the authors.

## Please also record
Your name or pseudonym, your experience with GitHub Actions (none / some / regular), and the date you finished
(a short note at the end of your e-mail is enough). Your identity can be reported as "an independent rater".
"""

if __name__ == "__main__":
    main()
