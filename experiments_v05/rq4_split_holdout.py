"""RQ4 re-analysis on the ORIGINAL run histories (rq4/raw/*.json, unchanged): no new download needed.

(1) Baseline reproduction: the published estimate (S1 + S2, multiplier 1.5, filter smells_unchanged) must come out
    as 953.7 of 84,824.1 job minutes (1.12 %); the script stops if it does not.
(2) Split of the S1 waste by job conclusion. A job whose conclusion is `cancelled` was stopped by a person or by
    another workflow rule; it is not evidence of a hung job, so variants that drop `cancelled` (or keep only
    `timed_out`) are reported next to the published one.
(3) Temporal hold-out. For every repository the runs (filter smells_unchanged) are split at the median run date.
    The S1 timeout of each file is derived from the FIRST half only and the saving is evaluated on the SECOND half
    only, so the timeout is never fitted on the runs that are evaluated. Files with fewer than 20 successful jobs in
    the first half get no timeout (S1 not evaluable). The cost of a too short timeout is reported as the number of
    successful jobs in the evaluation half that the timeout would have stopped.
(4) Uncertainty: pooled share and mean of per-repository shares with a bootstrap over repositories
    (10,000 resamples, seed 2026), as in the paper.

Writes experiments_v05/results/rq4_*.csv. Run from the project root:  python experiments_v05/rq4_split_holdout.py
"""
import csv
import json
import os
import sys
from collections import defaultdict

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import rq4_savings as q  # noqa: E402
from workflowtrim.savings import PLATFORM_LIMIT_MINUTES, S1_CONCLUSIONS, estimate_from_runs  # noqa: E402

OUT = os.path.join(ROOT, "experiments_v05", "results")
os.makedirs(OUT, exist_ok=True)
MULT = 1.5


def hang_like(j, minutes):
    """failure, timed_out, or a job that ended `cancelled` after running to the platform limit (GitHub reports a job killed
    by its timeout as cancelled); a `cancelled` job that stopped earlier was stopped by a person or a rule."""
    return j["conclusion"] in ("failure", "timed_out") or (j["conclusion"] == "cancelled" and minutes >= PLATFORM_LIMIT_MINUTES - 1)


def ts(s):
    return q._ts(s)


def select_runs(raw, key="stable_since"):
    changed = {f: ts(d) for f, d in (raw.get(key) or raw["changed"]).items() if d}
    return [r for r in raw["runs"] if (f := r["path"].rsplit("/", 1)[-1]) in changed and ts(r["created_at"]) >= changed[f]]


def estimate(raw, runs, smells, names, **kw):
    jobs = {r["id"]: raw["jobs"][str(r["id"])] for r in runs}
    return estimate_from_runs(runs, jobs, smells, MULT, names, **kw)


def bootstrap(per_repo, n=10000, seed=2026):
    """per_repo: [(waste, job_minutes)]. 95 % interval of the pooled share and of the mean per-repository share
    (same procedure as jss_extra.py: numpy default_rng(seed), resample repositories)."""
    rng = np.random.default_rng(seed)
    waste = np.array([w for w, _ in per_repo], float)
    jm = np.array([j for _, j in per_repo], float)
    share = np.where(jm > 0, 100 * waste / np.where(jm > 0, jm, 1), 0.0)
    idx = rng.integers(0, len(per_repo), (n, len(per_repo)))
    pooled = 100 * waste[idx].sum(axis=1) / np.maximum(jm[idx].sum(axis=1), 1e-9)
    mean = share[idx].mean(axis=1)
    lo, hi = np.percentile(pooled, [2.5, 97.5])
    mlo, mhi = np.percentile(mean, [2.5, 97.5])
    return (round(float(lo), 2), round(float(hi), 2)), (round(float(mlo), 2), round(float(mhi), 2))


def summarise(name, rows):
    waste = sum(r["waste"] for r in rows)
    jm = sum(r["job_minutes"] for r in rows)
    ci_p, ci_m = bootstrap([(r["waste"], r["job_minutes"]) for r in rows])
    return {"variant": name, "repos": len(rows), "job_minutes": round(jm, 1), "waste_minutes": round(waste, 1),
            "pooled_pct": round(100 * waste / jm, 2) if jm else 0, "pooled_ci95": f"[{ci_p[0]}, {ci_p[1]}]",
            "mean_repo_pct": round(sum(100 * r["waste"] / r["job_minutes"] for r in rows if r["job_minutes"]) / len(rows), 2),
            "mean_repo_ci95": f"[{ci_m[0]}, {ci_m[1]}]", "repos_with_waste": sum(1 for r in rows if r["waste"] > 0)}


def main():
    snap, stratum, smells, s1_jobs = q.load()
    per = defaultdict(list)           # variant -> rows per repo
    by_conc = defaultdict(lambda: defaultdict(lambda: {"jobs": 0, "minutes": 0.0}))
    holdout_detail = []
    for name in sorted(n for n in os.listdir(q.RAW) if n.endswith(".json")):
        raw = json.load(open(os.path.join(q.RAW, name), encoding="utf-8"))
        repo = raw["repo"]
        names = {f: q.job_names(repo, f, keys) for f, keys in s1_jobs[repo].items()}
        runs = select_runs(raw)

        # (1)+(2) full window, in-sample timeout, variants by S1 conclusion set
        variants = {"A published (S1: failure+cancelled+timed_out, S2)": {"s1_conclusions": S1_CONCLUSIONS},
                    "B S1 hang-like only (failure, timed_out, cancelled at the 360-min limit) + S2": {"s1_job_filter": hang_like},
                    "C S1 failure+timed_out only (no cancelled job) + S2": {"s1_conclusions": ("failure", "timed_out")},
                    "D S2 only (no S1)": {"s1_conclusions": ()}}
        for v, kw in variants.items():
            e = estimate(raw, runs, smells[repo], names, **kw)
            per[v].append({"repo": repo, "waste": e["minutes"], "job_minutes": e["job_minutes"]})
            if v.startswith("A"):
                for c, d in e["by_conclusion"].items():
                    by_conc[repo][c]["jobs"] += d["jobs"]
                    by_conc[repo][c]["minutes"] += d["minutes"]
                per["_S1_success_over_in_sample"].append({"repo": repo, "waste": e["S1_success_over"]["jobs"], "job_minutes": 1})

        # (3) temporal hold-out
        runs_sorted = sorted(runs, key=lambda r: r["created_at"])
        cut = len(runs_sorted) // 2
        early, late = runs_sorted[:cut], runs_sorted[cut:]
        if not early or not late:
            continue
        early_est = estimate(raw, early, smells[repo], names)
        late_in = estimate(raw, late, smells[repo], names)                                # timeout from the late runs themselves
        late_out = estimate(raw, late, smells[repo], names, timeouts=early_est["timeouts"])  # timeout from the early runs
        late_out_nc = estimate(raw, late, smells[repo], names, timeouts=early_est["timeouts"], s1_job_filter=hang_like)
        s2_only = estimate(raw, late, smells[repo], names, s1_conclusions=())
        for v, e in [("E hold-out evaluation half, timeout fitted on the same half (in-sample)", late_in),
                     ("F hold-out: timeout from the first half, evaluated on the second half", late_out),
                     ("G hold-out as F, S1 hang-like jobs only (failure, timed_out, cancelled at the limit)", late_out_nc),
                     ("H second half, S2 only", s2_only)]:
            per[v].append({"repo": repo, "waste": e["minutes"], "job_minutes": e["job_minutes"]})
        holdout_detail.append({"repo": repo, "stratum": stratum[repo], "runs_early": len(early), "runs_late": len(late),
                               "files_with_timeout_from_early": len(early_est["timeouts"]),
                               "job_minutes_late": late_out["job_minutes"], "waste_in_sample": late_in["minutes"],
                               "waste_holdout": late_out["minutes"], "waste_holdout_hang_like_only": late_out_nc["minutes"],
                               "s2_only": s2_only["minutes"], "success_jobs_wrongly_stopped": late_out["S1_success_over"]["jobs"]})

    # ---- checks and output
    base = summarise("A published (S1: failure+cancelled+timed_out, S2)", per["A published (S1: failure+cancelled+timed_out, S2)"])
    assert (base["waste_minutes"], base["job_minutes"], base["pooled_pct"]) == (953.7, 84824.1, 1.12), base
    print("Baseline reproduced: 953.7 / 84,824.1 job minutes = 1.12 %  [OK]\n")

    rows = [summarise(v, r) for v, r in per.items() if not v.startswith("_")]
    with open(os.path.join(OUT, "rq4_variants.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("Variants (pooled share of job minutes; bootstrap over repositories, 10,000 resamples, seed 2026)")
    for r in rows:
        print(f"  {r['variant']:<82} repos {r['repos']:>2}  waste {r['waste_minutes']:>8} of {r['job_minutes']:>9} min = "
              f"{r['pooled_pct']:>5}% {r['pooled_ci95']:<14} mean/repo {r['mean_repo_pct']:>5}% {r['mean_repo_ci95']:<14} "
              f"with waste {r['repos_with_waste']}")

    tot = defaultdict(lambda: {"jobs": 0, "minutes": 0.0})
    for repo, d in by_conc.items():
        for c, v in d.items():
            tot[c]["jobs"] += v["jobs"]
            tot[c]["minutes"] += v["minutes"]
    with open(os.path.join(OUT, "rq4_by_conclusion.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["repo", "conclusion", "jobs", "minutes"])
        for repo, d in sorted(by_conc.items()):
            for c, v in sorted(d.items()):
                w.writerow([repo, c, v["jobs"], round(v["minutes"], 1)])
    print("\nMinutes of the published estimate (variant A) by job conclusion, after removing double counting:")
    for c, v in sorted(tot.items(), key=lambda kv: -kv[1]["minutes"]):
        print(f"  {c:<10} jobs {v['jobs']:>4}  minutes {v['minutes']:>8.1f}")
    print("  (cancelled_at_limit = ran 359 min or more before ending cancelled, i.e. killed by the platform limit; S2 minutes\n   include jobs of any conclusion that a newer pull-request run superseded.)")

    with open(os.path.join(OUT, "rq4_holdout_by_repo.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(holdout_detail[0]))
        w.writeheader()
        w.writerows(holdout_detail)
    ok = [h for h in holdout_detail if h["files_with_timeout_from_early"] > 0]
    print(f"\nHold-out: {len(holdout_detail)} repositories split; {len(ok)} have at least one file with a timeout "
          f"derived from the first half (>= 20 successful jobs); S1 is not evaluable for the other "
          f"{len(holdout_detail) - len(ok)}.")
    print(f"Successful jobs in the evaluation half that the first-half timeout would have stopped: "
          f"{sum(h['success_jobs_wrongly_stopped'] for h in holdout_detail)}")


if __name__ == "__main__":
    main()
