# Security rules

Opt-in with `--security` (command line) or the checkbox in the web app. GitHub Actions only. They are report-only, are not part of the study, and do not cover every risk.

{% raw %}
| Id | Reports | What to do |
|---|---|---|
| SEC1 | an action not pinned to a full commit SHA (advisory for `actions/*`, `github/*`) | pin it, keep the tag in a comment |
| SEC2 | `pull_request_target` that checks out the pull request's code (advisory: the trigger alone) | use `pull_request`, or do not run the checked-out code |
| SEC3 | `permissions: write-all` (advisory: no `permissions:` at all) | list only the rights the jobs need |
| SEC4 | outsider-controlled text such as `${{ github.event.issue.title }}` inside a script | pass it through `env:` and quote the variable |
{% endraw %}

[Back](index.md)
