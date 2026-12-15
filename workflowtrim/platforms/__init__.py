"""One engine for every CI system (v1.4). Each system is an adapter (a Platform) with the same interface, so the
command line, the web app and SARIF output work the same way for all of them:

    platform = PLATFORMS["gitlab"]
    results = platform.results(name, text)        # finding dicts, or None when the text is not such a file
    outcome = platform.fix(text, timeout=30)      # fixed text, applied, left to a person, safety checks

GitHub Actions is the system the WorkflowTrim study evaluated; its adapter only wraps the unchanged detector
(rules.py) and repair engine (repair.py). GitLab CI and Jenkins are experimental."""
from .base import Outcome, Platform
from .github import GitHubActions
from .gitlab import GitLabCI
from .jenkins import Jenkins

PLATFORMS = {p.key: p for p in (GitHubActions(), GitLabCI(), Jenkins())}

__all__ = ["PLATFORMS", "Outcome", "Platform"]
