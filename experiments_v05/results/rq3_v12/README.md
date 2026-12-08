# RQ3 re-run with repair v0.12 (8 Dec 2026)

Produced by `rq3_repair.py` (RQ3_SEED=2028) with detector rules v0.6 and repair v0.12, run in a scratch copy so that
`rq3/` and `experiments_v05/results/rq3_v06/` were not overwritten. Snapshot: the same 9,128 files (`rq3/snapshot.csv`).

Compared with `rq3_v06/` (repair v0.11), the 24,551 findings are identical; only these outcomes change:

| Smell | v0.11 | v0.12 | Change |
|---|---|---|---|
| S3 | 563 repaired | 543 repaired | 20 newly skipped |
| S5 | 1,216 repaired | 1,344 repaired | 128 newly repaired (jobs with their own `if:` get a combined condition) |
| S2 | 1,898 repaired | 1,898 repaired | none: the 12 S2 findings with a shared concurrency group were already skipped in v0.11 |

The 20 new S3 skips (the console output files them under older reasons, because `rq3_repair.py` does not know the new ones):
- 4 jobs redirect the package manager's cache directory on purpose (NousResearch/hermes-agent ×2, Sidiora-Labs/Paxeer-X-Network, unslothai/unsloth composer);
- 6 jobs run the setup action before `actions/checkout` (CommunitySolidServer ×5, prestodb/presto);
- 1 job checks out into directories that do not hold the lock file (unslothai/unsloth smoke-install);
- 9 jobs have no `actions/checkout` at all and get their sources from `download-artifact`, a composite action or git
  (Apicurio ×5, apache/echarts, kestra-io/kestra, netty/netty, oracle/graal). This skip is conservative: some of them
  (e.g. kestra's composite checkout action) may have been safe.

Automatic checks: all 7,609 files repaired for all smells pass every check (parses, smells removed, steps unchanged,
no new actionlint error, idempotent, no new smell). The share of repairs that change only repair lines falls from 99.0 % to
97.9 % because the S5 repair now edits an existing `if:` line (S5: 94.8 %). No repair of v0.12 has been reviewed by a person.
