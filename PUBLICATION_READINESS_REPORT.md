# Publication readiness report (4 Dec 2026)

**Rating: requires major revisions, now narrower.** The software and the paper are materially stronger than on 3 Dec; the largest gap, independent human validation, cannot be closed by software and is prepared but not done.

## What changed
| Weakness (audit) | Status |
|---|---|
| S2 repair overwrites explicit `false` | Fixed, tested |
| S3 detector fires on jobs that install nothing, on `setup-go` v4+ | Fixed; 20 of 22 labelled FPs disappear (post-hoc); 3 of 28 labelled TPs are lost |
| S4 fires on release/deploy/scan workflows | Fixed; 18 of 25 labelled FPs removed, 5 more advisory; 5 of 25 TPs lost, 7 advisory |
| Repair may change a step | Safety net added; v1.0's one failure resolved |
| RQ4 mixes cancelled jobs with hangs | Split by conclusion; published 1.12 % becomes 0.72 % (hang-like) / 0.63 % (S2 only); one job is 37 % of the total |
| RQ4 timeout fitted on evaluated runs | Temporal hold-out: 1.00 % (0.53 % hang-like); identical to in-sample here |
| Prepared-but-unrun studies in Limitations | Removed from the claims; stated as not done |
| Novelty against GHA-SmellFix, Decision Models | Related work and Table I updated; claim narrowed to the combination |
| Independent labels | **Package ready, labels missing** |
| Maintainer feedback | Not done; no claim made |

## Still blocking a strong submission
1. No independent labels (precision, recall, repair correctness are author-judged). 2. The v0.5/v0.10 improvements are validated only by automatic checks and a post-hoc diagnostic. 3. RQ4 has 20 repositories. 4. ICSME 2027 template unverified; no TeX here.

## Venues (official pages read on 4 Dec 2026)
ICSME 2027 research track: abstract 19 Feb, paper 26 Feb 2027 (format unverified). EASE 2027 research track: abstract 15 Jan, paper 22 Jan 2027, ACM template, double anonymous, 10 + 2 pages. MSR 2027 and SANER 2027 have closed. No acceptance is implied.

## Deliverables
Updated paper (identifying and anonymised, Word and PDF, 11 pages with references from page 10) in the IEEE submission folder; software on the development branch; package and scripts under `validation/` and `experiments_v05/`.
