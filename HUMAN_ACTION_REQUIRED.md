# Human action required

## For the authors
1. **Recruit one independent rater** (not a co-author, knows GitHub Actions YAML, will not use an AI assistant to label). Give them only `validation/package_for_rater/` (rater sheet, guidelines, `workflows/`). Never give them `validation/PRIVATE_answer_key/`. Note that the original author labels are public in `rq2/` on GitHub; ask the rater not to look at them.
2. Rater time: about 10 to 11 hours (149 findings, 42 files, 100 fresh findings). Optional second tier: 3 hours for `validation/repair_review_60/` (independent rater and one author, each in their own copy).
3. One author labels the 100 fresh S3/S4 findings independently (save as `author_fresh_labels.csv`: `item_id,label` with Yes/No/Uncertain) for an agreement figure.
4. Send me the completed files; I run `experiments_v05/analyze_independent_validation.py` and update Sections VII-B, VII-F, IX and X of the paper with the real results, whatever they are.
5. Decide the venue and route: ICSME 2027 research track (abstract 19 Feb, paper 26 Feb 2027; template unverified) or EASE 2027 (abstract 15 Jan, paper 22 Jan 2027; ACM `acmart`, double anonymous). Do not submit the same work to both, and decide whether the JSS manuscript is ever submitted (it still reports the v1.0 results).
6. Confirm the author line of Dr. Arvind Kumar. It was left exactly as in the agreed manuscript ("Dr. Arvind Kumar (corresponding author)"); you asked for no added role label, so confirm whether "(corresponding author)" should stay. Authorship in `CITATION.cff` and Zenodo (three authors) still differs from the paper (four authors); I did not change it.
7. Arrange the institutional **Turnitin / iThenticate** check on the final PDF before submission.
8. If you want maintainer feedback or the original-baseline run, give explicit approval first (nothing was sent to any maintainer).
9. Create the venue-specific LaTeX/ACM build on a machine with TeX (none here), or accept the Word/PDF build for an IEEE-format venue after the official template is confirmed.
10. Publish a release/DOI only if you want to cite the revised version; merging the branch into `main` and any release are your decisions.

## Needs credentials or external access
- GitHub token for authenticated runs (more RQ4 repositories, fresh downloads).
- Access to the ICSME 2027 call once it is published.
