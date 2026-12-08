"""Spot-check numbers that the manuscript / audit attributes to the cited papers against the PDFs in `research author pdf/`.

Usage (project root):  python experiments_v05/verify_cited_pdf_claims.py
Output: experiments_v05/results/cited_pdf_claims_check.csv (one row per claim: PASS if the string occurs in the PDF text).
This checks that a number OCCURS in the paper's text; it does not replace reading the claim in context (see the
page notes of the audit report, section F). A paper without a PDF in the project is reported as NO_PDF, never as verified.
"""
import csv
import os
import re

import pypdf

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PDFS = os.path.join(ROOT, "research author pdf")
OUT = os.path.join(ROOT, "experiments_v05", "results", "cited_pdf_claims_check.csv")

CLAIMS = [
    ("khatamiSCAM2024b.pdf", "Khatami et al., SCAM 2024", r"10,012", "10,012 commits mined"),
    ("khatamiSCAM2024b.pdf", "Khatami et al., SCAM 2024", r"\b83\b", "83 projects"),
    ("khatamiSCAM2024b.pdf", "Khatami et al., SCAM 2024", r"\b40\b.{0,40}pull|pull.{0,40}\b40\b", "40 pull requests"),
    ("icse2024_workflows.pdf", "Bouzenia and Pradel, ICSE 2024", r"8\.1\s?%", "8.1 % of runs time out"),
    ("icse2024_workflows.pdf", "Bouzenia and Pradel, ICSE 2024", r"4\.1\s?%", "4.1 % cancel-in-progress"),
    ("icse2024_workflows.pdf", "Bouzenia and Pradel, ICSE 2024", r"3\.5\s?%", "3.5 % with 1.1 x job timeout"),
    ("ase22-zhang-buildsonic.pdf", "Zhang et al., BuildSonic, ASE 2022", r"\b288\b", "288 pull requests"),
    ("ase22-zhang-buildsonic.pdf", "Zhang et al., BuildSonic, ASE 2022", r"12\.4\s?%", "12.4 %"),
    ("30286-1165-24731-1-10-20240920.pdf", "Freitas and Rocha, GASH, VEM 2024", r"\b446\b", "446 smells"),
    ("3617555.3617870.pdf", "Yasa et al., PROMISE 2023", r"\b8\b.{0,30}project|project.{0,30}\b8\b|eight", "8 projects"),
    ("vassallo2019.pdf", "Vassallo et al., ICSE 2019", r"18,474", "18,474 builds"),
    ("vassallo2019.pdf", "Vassallo et al., ICSE 2019", r"3,823", "3,823 high-severity instances"),
    ("zampetti2020.pdf", "Zampetti et al., EMSE 2020", r"\b79\b", "79 smells"),
    ("zampetti2020.pdf", "Zampetti et al., EMSE 2020", r"time-?out", "timeout smell catalogued"),
    ("2103.12224v1.pdf", "Kinsman et al., MSR 2021", r"416,266", "416,266 repositories"),
    ("2103.12224v1.pdf", "Kinsman et al., MSR 2021", r"0\.7\s?%", "0.7 % adopted GitHub Actions"),
    ("2409.02366v1.pdf", "Valenzuela-Toledo et al.", r"\b183\b", "183 projects"),
    ("2604.17662v1.pdf", "Khatami, Brandt, Zaidman, EASE 2026", r"213,640", "213,640 runs"),
    ("2604.17662v1.pdf", "Khatami, Brandt, Zaidman, EASE 2026", r"\b742\b", "742 repositories"),
    ("2604.17662v1.pdf", "Khatami, Brandt, Zaidman, EASE 2026", r"18\.6\s?%", "18.6 % scheduled"),
]
NO_PDF = ["Hilton et al.", "Ghaleb et al.", "Hasan et al.", "Abrokwah et al.", "Rostami et al.", "GHA-SmellFix", "Decision models", "GHA-Repair"]
_CACHE = {}


def pages_of(path):
    if path not in _CACHE:
        r = pypdf.PdfReader(path)
        _CACHE[path] = [(i + 1, re.sub(r"\s+", " ", p.extract_text() or "")) for i, p in enumerate(r.pages)]
    return _CACHE[path]


def main():
    rows = []
    for fn, paper, pat, what in CLAIMS:
        path = os.path.join(PDFS, fn)
        if not os.path.exists(path):
            rows.append((paper, fn, what, "NO_PDF", ""))
            continue
        hits = [p for p, t in pages_of(path) if re.search(pat, t, re.I)]
        rows.append((paper, fn, what, "PASS" if hits else "FAIL", ",".join(map(str, hits[:6]))))
    for p in NO_PDF:
        rows.append((p, "", "(no PDF in the project; not verified)", "NO_PDF", ""))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["paper", "pdf", "claim", "result", "pdf_pages_with_match"])
        w.writerows(rows)
    for r in rows:
        print(" | ".join(r))
    print(f"\nPASS {sum(r[3] == 'PASS' for r in rows)}  FAIL {sum(r[3] == 'FAIL' for r in rows)}  NO_PDF {sum(r[3] == 'NO_PDF' for r in rows)}")


if __name__ == "__main__":
    main()
