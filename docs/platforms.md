# GitLab CI and Jenkins (experimental)

Not evaluated on a labelled data set and not part of the study. Repairs only insert lines. There is no offline linter, so validate a repaired file with GitLab's CI Lint or the Jenkins declarative linter.

| Smell | GitLab CI | Jenkins |
|---|---|---|
| S1 | job `timeout` | pipeline `timeout` |
| S2 | `interruptible: true`, never on deployments | `abortPrevious`, not if the file deploys or waits for input |
| S3 | `cache` for npm, pip, Gradle | not checked |
| S4, S6 | reported, not repaired | not checked |
| S7 | reported, not repaired | reported, not repaired |
| S8 | `expire_in: 1 week` | `buildDiscarder` for old artifacts |

Every system is an adapter in `workflowtrim/platforms/` with the same four steps: detect, repair, check, diff. To add a system, subclass `Platform` and register it in `PLATFORMS`.

[Back](index.md)
