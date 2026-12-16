# Security policy

## Supported versions

| Version | Security fixes |
|---|---|
| v1.4 development (`dev/v1.4-fixes`) and the next release | yes |
| v1.0 to v1.2 (archived research releases on Zenodo) | no, they are kept unchanged for reproducibility |

## Reporting a vulnerability

Please report it privately: on the repository page open **Security → Report a vulnerability**
(<https://github.com/Ujjwalraj1808/workflowtrim/security/advisories/new>). Do not open a public issue.

Please include the version (`workflowtrim --version`), the command you ran and, if possible, a small file that shows
the problem. WorkflowTrim is maintained by a student; I aim to answer within 7 days.

Things that matter most here: anything that could leak a `GITHUB_TOKEN`, a repair that makes a workflow less safe,
and `--create-pr` writing anywhere other than its own new branch.

The security rules of the tool itself (SEC1 to SEC4, `--security`) report problems in *your* workflow files; a
missed or wrong SEC finding is a normal bug report, not a vulnerability.
