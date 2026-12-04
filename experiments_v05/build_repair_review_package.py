"""Prepare the 60-item human review of repair v0.10 (10 repairs per repairable smell, seed 2028, none of the 120
repairs of the first review and none of the pilot sample). Human labels are NOT created here.

Input : experiments_v05/results/rq3_v05/review_60_with_diffs_UNLABELLED.xlsx (written by rq3_repair.py, RQ3_SEED=2028)
Output: validation/repair_review_60/  (give to the independent rater and one author; each fills a copy)
Run from the project root:  python experiments_v05/build_repair_review_package.py
"""
import os
import shutil

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "experiments_v05", "results", "rq3_v05", "review_60_with_diffs_UNLABELLED.xlsx")
OUT = os.path.join(ROOT, "validation", "repair_review_60")


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    wb = load_workbook(SRC)
    ws = wb.active
    assert ws.max_row - 1 == 60, ws.max_row
    for row in ws.iter_rows(min_row=2):                       # make sure no label is pre-filled
        row[5].value = None
        row[6].value = None
    dv = DataValidation(type="list", formula1='"correct,incorrect,unsure"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"F2:F{ws.max_row}")
    for c in ws[1]:
        c.font = Font(bold=True)
    for col, w in zip("ABCDEFGHI", (7, 28, 30, 6, 90, 12, 50, 40, 30)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    wb.save(os.path.join(OUT, "repair_review_60.xlsx"))
    protocol = open(os.path.join(ROOT, "rq3", "REVIEW.md"), encoding="utf-8").read()
    protocol = protocol[protocol.index("## Label"):]
    with open(os.path.join(OUT, "README_REPAIR_REVIEW.md"), "w", encoding="utf-8") as f:
        f.write(README + "\n" + protocol)
    print("written", OUT)


README = """# Review of 60 automatic repairs (repair v0.10)

Who: one independent person (not a co-author) AND one author, **each filling their own copy** of
`repair_review_60.xlsx` without seeing the other's labels. Resolve disagreements only after both have finished.

For each row: read the `diff` (unified diff of the repaired workflow), open `file_url` (the file at the snapshot
commit) when you need context, and write in column `label` one of:
`correct`, `incorrect` or `unsure`, and one short sentence in `note` for every `incorrect` and `unsure`.
Labels are assigned by you, without an AI assistant. Time: about 3 minutes per row (3 hours).

The checks that ran automatically (the file parses, the smell is gone, the jobs and steps are unchanged, no new
actionlint error) say nothing about whether the workflow still *behaves* as intended. That is your question.

Return the completed file(s) to the authors. Do not discuss rows with anyone before returning them.
"""

if __name__ == "__main__":
    main()
