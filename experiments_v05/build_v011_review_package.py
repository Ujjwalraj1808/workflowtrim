"""Build the review package for the human review of repair v0.11 (decision package of 7 Dec 2026).

Usage (project root):  python experiments_v05/build_v011_review_package.py
Reads (read only): experiments_v05/results/rq3_v06/{review_60_with_diffs_UNLABELLED.xlsx,repairs.csv}, rq3/snapshot.csv,
rq3/files/, rq3/pilot_sample.csv, validation/repair_review_60/repair_review_60.xlsx (the v0.10 sample already reviewed).
Writes (new folder, git-ignored with validation/): validation/v011_review_package/
  reviewer_A_sheet.xlsx, reviewer_B_sheet.xlsx   blank sheets (same items, different row order), sheets: review, rubric, rater_info
  adjudication_sheet.xlsx                         blank, for the adjudicator
  sample_manifest.csv                             AUTHORS ONLY: stratum, source and overlap of every item
  package_checksums.csv                           SHA-256 of the generated files
No label is generated: the label and note columns are empty. Seeds: 2028 (primary sample, already drawn by
rq3_repair.py) and 2029 (supplement).

Sample design (documented in V011_HUMAN_REVIEW_PROTOCOL.md):
  primary    60  the stratified random sample of repair v0.11 (10 per repairable smell), unchanged
  S3 risk    10  extra S3 repairs (S3 had the largest defect count in the review of repair v0.8)
  S6 / S8     5+5 extra items for the two smells on which the two v0.10 reviewers disagreed on all ten items
  churn      10  repairs whose diff removes lines that are not repair lines (re-indentation, the M028/M029 pattern)
"""
import csv
import hashlib
import os
import random
import sys

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from workflowtrim.repair import diff, repair  # noqa: E402

OUT = os.environ.get("V011_OUT", os.path.join(ROOT, "validation", "v011_review_package"))
SEED_SUPPLEMENT = 2029
S1_TIMEOUT = 30          # as in rq3_repair.py (no run history is used in RQ3)
LABELS = "correct,incorrect,unsafe,unresolved"

RUBRIC = [
    ("correct", "The diff does what the smell's repair intends AND the workflow otherwise behaves exactly as before (same triggers except the intended S6 restriction, same jobs and steps on the same events, same artifacts). Formatting-only differences do not matter."),
    ("incorrect", "The repair does not do what it intends, or changes behaviour in a way that is visible quickly and harmless to data and releases: wrong cache type or lock-file path (the job fails or caches nothing), wrong job or step touched, a timeout placed where it has no effect. Write what is wrong in `note`."),
    ("unsafe", "The repair could silently damage a process that must not break, even if the workflow still runs: an S1 timeout that would kill a normal long-running job; an S2 cancellation of a run that must finish (deploy, release); an S5 guard that stops scheduled runs the owners rely on; an S6 restriction that stops runs that were required for branches without a pull request or leaves a required check pending; an S8 retention shorter than a later job or a person needs. Write the failure scenario in `unsafe_scenario`."),
    ("unresolved", "The decision needs information that is not in the diff or at the linked snapshot commit after you have looked (branch protection, repository settings, release process, a local action or script that is not shown). Write exactly what is missing in `note`. Do not guess."),
]
RULES = [
    ("S1", "timeout-minutes added. The value is a fixed 30 minutes here (RQ3 uses no run history). Judge placement and scope. Mark `unsafe` if the job plainly runs longer than 30 minutes in normal operation (release, deploy, long test suite) and say how you know."),
    ("S2", "concurrency added or completed. PR runs of the same PR share a group; other events get their own group (run id) and are never cancelled. `incorrect` if an existing group string was dropped; `unsafe` if a deploy/release run can now be cancelled."),
    ("S3", "cache: input added to a setup action. The cache type must match the install command of the same job and the lock/requirements file must exist in the directory where the install runs (check cache-dependency-path). `incorrect` if the file is missing or the type is wrong."),
    ("S5", "if: added to jobs of a scheduled workflow so that scheduled runs do not execute in forks. `unsafe` if non-scheduled runs are skipped or the upstream repository name is wrong."),
    ("S6", "push restricted to the default branch while pull_request is also a trigger. `unsafe` if pushes to other branches (release, hotfix) were the only trigger of a needed run or leave a required check pending; `unresolved` if branch protection decides."),
    ("S8", "retention-days: 7 added to upload-artifact. `unsafe` if a later job, a release step or a person needs the artifact for longer than seven days (look for needs:, environment approvals, download-artifact in other workflows); `unresolved` if that cannot be seen."),
]
COLS = ["id", "repo", "file", "smell", "diff", "file_url", "repo_url", "label", "unsafe_scenario", "evidence_used", "minutes_spent", "note"]


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def key(r):
    return (r["repo"], r["file"], r["smell"])


def write_sheet(path, order):
    wb = Workbook()
    ws = wb.active
    ws.title = "review"
    ws.append(COLS)
    for it in order:
        ws.append([it["id"], it["repo"], it["file"], it["smell"], it["diff"], it["file_url"], it["repo_url"], "", "", "", "", ""])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=c.column_letter in "EIJL", vertical="top")
    for col, w in zip("ABCDEFGHIJKL", (7, 24, 24, 6, 90, 14, 14, 12, 40, 30, 8, 40)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B2"
    dv = DataValidation(type="list", formula1=f'"{LABELS}"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"H2:H{len(order) + 1}")
    ru = wb.create_sheet("rubric")
    ru.append(["label", "definition"])
    for r in RUBRIC:
        ru.append(list(r))
    ru.append([])
    ru.append(["smell", "what to look at"])
    for r in RULES:
        ru.append(list(r))
    ru.column_dimensions["A"].width = 12
    ru.column_dimensions["B"].width = 150
    for row in ru.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    info = wb.create_sheet("rater_info")
    info.append(["field", "value (fill in yourself)"])
    for f in ("full name", "role (reviewer A / reviewer B)", "relation to the authors (none / co-author / supervisor / classmate / other)",
              "GitHub Actions experience (years)", "date started", "date finished", "AI assistant used for any label? (no / yes: how)"):
        info.append([f, ""])
    info.column_dimensions["A"].width = 70
    info.column_dimensions["B"].width = 50
    wb.save(path)


def main():
    os.makedirs(OUT, exist_ok=True)
    primary = pd.read_excel(os.path.join(ROOT, "experiments_v05", "results", "rq3_v06", "review_60_with_diffs_UNLABELLED.xlsx"), sheet_name=0)
    primary_keys = {key(r) for r in primary.to_dict("records")}
    old = pd.read_excel(os.path.join(ROOT, "validation", "repair_review_60", "repair_review_60.xlsx"), sheet_name=0)
    old_keys = {key(r) for r in old.to_dict("records")}
    with open(os.path.join(ROOT, "rq3", "pilot_sample.csv"), newline="", encoding="utf-8") as fh:
        pilot = {(r["repo"], r["file"], r["smell"]) for r in csv.DictReader(fh)}
    with open(os.path.join(ROOT, "rq3", "snapshot.csv"), newline="", encoding="utf-8") as fh:
        snap = {r["repo"]: r for r in csv.DictReader(fh)}
    reps = pd.read_csv(os.path.join(ROOT, "experiments_v05", "results", "rq3_v06", "repairs.csv"))
    reps = reps[reps.scope != "all"].copy()
    reps["smell"] = reps["scope"]
    reps["k"] = list(zip(reps.repo, reps.file, reps.smell))
    taken = set(primary_keys)
    rng = random.Random(SEED_SUPPLEMENT)

    def draw(mask_df, n, stratum):
        df = mask_df[~mask_df.k.isin(taken | pilot)].sort_values(["repo", "file"])
        pick = rng.sample(df.to_dict("records"), min(n, len(df)))
        for r in pick:
            taken.add(r["k"])
        return [(stratum, r) for r in pick]

    sup = []
    sup += draw(reps[reps.smell == "S3"], 10, "supplement_S3")
    sup += draw(reps[reps.smell == "S6"], 5, "supplement_S6")
    sup += draw(reps[reps.smell == "S8"], 5, "supplement_S8")
    sup += draw(reps[reps.unrelated_lines_removed > 0], 10, "supplement_formatting_churn")

    items = []
    for i, r in enumerate(primary.to_dict("records"), 1):
        items.append({"id": f"V{i:03d}", "stratum": "primary_random_seed2028", "source_id": r["id"],
                      **{c: r[c] for c in ("repo", "file", "smell", "diff", "file_url", "repo_url")}})
    n = len(items)
    for stratum, r in sup:
        n += 1
        path = os.path.join(ROOT, "rq3", "files", f"{r['repo'].replace('/', '__')}__{r['file']}")
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        fixed, applied = repair(text, repo=r["repo"], default_branch=snap[r["repo"]]["default_branch"], timeout=S1_TIMEOUT, smells={r["smell"]})
        if not applied:
            raise SystemExit(f"repair no longer applies for {r['k']}: stored repairs.csv and the code disagree")
        commit = snap[r["repo"]]["commit"]
        items.append({"id": f"V{n:03d}", "stratum": stratum, "source_id": "", "repo": r["repo"], "file": r["file"], "smell": r["smell"],
                      "diff": diff(text, fixed, r["file"])[:32000],
                      "file_url": f"https://github.com/{r['repo']}/blob/{commit}/.github/workflows/{r['file']}",
                      "repo_url": f"https://github.com/{r['repo']}/tree/{commit}"})

    a_order, b_order = list(items), list(items)
    random.Random(1).shuffle(a_order)
    random.Random(2).shuffle(b_order)
    write_sheet(os.path.join(OUT, "reviewer_A_sheet.xlsx"), a_order)
    write_sheet(os.path.join(OUT, "reviewer_B_sheet.xlsx"), b_order)
    wb = Workbook()
    ws = wb.active
    ws.title = "adjudication"
    ws.append(["id", "smell", "reviewer_A_label", "reviewer_B_label", "final_label", "adjudicator", "decision_rule", "evidence", "date"])
    for it in items:
        ws.append([it["id"], it["smell"], "", "", "", "", "", "", ""])
    wb.save(os.path.join(OUT, "adjudication_sheet.xlsx"))

    man = pd.DataFrame([{k: v for k, v in it.items() if k != "diff"} for it in items])
    man["reviewed_in_v010_review"] = [(it["repo"], it["file"], it["smell"]) in old_keys for it in items]
    man.to_csv(os.path.join(OUT, "sample_manifest.csv"), index=False)
    sums = [(f, sha(os.path.join(OUT, f))) for f in sorted(os.listdir(OUT)) if f != "package_checksums.csv"]
    with open(os.path.join(OUT, "package_checksums.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "sha256"])
        w.writerows(sums)
    print(man.groupby(["stratum", "smell"]).size().to_string())
    print("items", len(items), "| also in the v0.10 review:", int(man.reviewed_in_v010_review.sum()))
    for f in ("reviewer_A_sheet.xlsx", "reviewer_B_sheet.xlsx"):
        sheet = load_workbook(os.path.join(OUT, f))["review"]
        assert all(sheet.cell(r, 8).value in (None, "") for r in range(2, sheet.max_row + 1)), "labels must be empty"


if __name__ == "__main__":
    main()
