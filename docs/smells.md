# Smells and fixes

| Id | Smell | Repaired |
|---|---|---|
| S1 | No job timeout | yes, with minutes from your own run history |
| S2 | Superseded pull-request runs keep running | yes |
| S3 | Dependencies downloaded on every run | yes |
| S4 | No path filtering | no: which paths matter is your decision |
| S5 | Scheduled jobs run on forks | yes |
| S6 | `push` and `pull_request` both run for one commit | yes (GitHub) |
| S7 | Full git clone | no: a build may need the history |
| S8 | Artifacts kept too long | yes |

"Advisory" marks a finding the file alone cannot decide, such as an explicit choice.

[Back](index.md)
