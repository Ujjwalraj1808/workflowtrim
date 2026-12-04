"""RQ1 sensitivity: prevalence with and without the 139 manually overridden repository classifications.

Uses the ORIGINAL detector-v0.4 data (repos.csv, findings.csv, review.csv, unchanged). Compares
  (A) the published corpus: automatic classification + 139 manual overrides (817 repositories), and
  (B) the automatic-only corpus: the repositories that the automatic classifier included and that were
      not touched by a manual override (the overridden repositories are removed, whichever way they went).
Writes experiments_v05/results/rq1_sensitivity.csv. Run from the project root.
"""
import math
import os

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "experiments_v05", "results")
os.makedirs(OUT, exist_ok=True)
S = [f"S{i}" for i in range(1, 9)]


def wilson(k, n, z=1.959964):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def summarise(name, inc, find):
    f = find[find.repo.isin(inc.repo)]
    n = len(inc)
    files = int((inc.n_workflows - inc.n_unparseable).sum())
    smelly_files = f.groupby(["repo", "file"]).ngroups
    row = {"corpus": name, "repositories": n, "workflow_files": int(inc.n_workflows.sum()), "parseable_files": files,
           "findings": len(f), "repos_with_smell": int(f.repo.nunique()),
           "repos_with_smell_pct": round(100 * f.repo.nunique() / n, 1),
           "files_with_smell_pct": round(100 * smelly_files / files, 1)}
    for s in S:
        k = int(f[f.smell == s].repo.nunique())
        lo, hi = wilson(k, n)
        row[f"{s}_repo_pct"] = round(100 * k / n, 1)
        row[f"{s}_ci"] = f"[{100 * lo:.1f}, {100 * hi:.1f}]"
        row[f"{s}_file_pct"] = round(100 * f[f.smell == s].groupby(["repo", "file"]).ngroups / files, 1)
    return row


def main():
    repos = pd.read_csv(os.path.join(ROOT, "repos.csv"), keep_default_na=False)
    find = pd.read_csv(os.path.join(ROOT, "findings.csv"), keep_default_na=False)
    rev = pd.read_csv(os.path.join(ROOT, "review.csv"), keep_default_na=False)
    ov = dict(zip(rev.repo, rev.excluded.str.strip()))
    repos["final"] = [ov.get(r, e) for r, e in zip(repos.repo, repos.excluded)]
    published = repos[repos.final == ""]
    auto_only = repos[(repos.excluded == "") & (~repos.repo.isin(rev.repo))]
    print(f"overrides in review.csv: {len(rev)}; overridden repositories included in the published corpus: "
          f"{int(published.repo.isin(rev.repo).sum())}; automatic-only corpus: {len(auto_only)}")
    rows = [summarise("published (auto + overrides)", published, find),
            summarise("automatic-only (overridden repos removed)", auto_only, find)]
    df = pd.DataFrame(rows).set_index("corpus").T
    df.to_csv(os.path.join(OUT, "rq1_sensitivity.csv"))
    print(df.to_string())


if __name__ == "__main__":
    main()
