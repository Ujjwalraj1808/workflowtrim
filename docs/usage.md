# Install and use

```
pip install "git+https://github.com/Ujjwalraj1808/workflowtrim.git@dev/v1.4-fixes"
```

| Task | Command |
|---|---|
| Scan a GitHub repository | `workflowtrim owner/repo` |
| Scan a folder of workflows | `workflowtrim --dir .github/workflows` |
| Preview a repair | `workflowtrim --file ci.yml --repair` |
| Also check security | add `--security` |
| Fail a CI job on findings | add `--fail-on finding` |
| Write SARIF for code scanning | add `--sarif out.sarif` |
| Preview a pull request with repairs | `workflowtrim owner/repo --pr` |
| GitLab CI / Jenkins | `workflowtrim --gitlab .gitlab-ci.yml` / `--jenkins Jenkinsfile` |

The original file is never changed: `--write` saves a `.repaired` copy. See the [README](https://github.com/Ujjwalraj1808/workflowtrim#readme) for every option.

[Back](index.md)
