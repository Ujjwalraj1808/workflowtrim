"""Shared helpers for reading a parsed GitHub Actions workflow, used by the detector (rules.py) and the repair
engine (repair.py) so that both see the same jobs, steps and commands (v1.4; before, each module had its own copy).
The functions accept the plain dicts of PyYAML and the CommentedMaps of ruamel.yaml alike."""

GRADLE_CACHE_ACTIONS = ("gradle/gradle-build-action", "gradle/actions/setup-gradle")


def jobs(wf):
    """{job key: job mapping} of the jobs that run steps. Empty when `jobs:` is missing, empty or not a mapping.
    Reusable-workflow calls (a job with `uses:`) are left out: they have no steps or timeout of their own."""
    js = wf.get("jobs")
    if not isinstance(js, dict):
        return {}
    return {name: job for name, job in js.items() if isinstance(job, dict) and "uses" not in job}


def steps(job):
    """The steps of a job that are mappings (malformed entries are ignored)."""
    return [s for s in (job.get("steps") or []) if isinstance(s, dict)]


def run_commands(steps_):
    """The shell commands of the `run` steps, comment lines dropped, as one text."""
    lines = "\n".join(str(s.get("run", "")) for s in steps_).splitlines()
    return "\n".join(l for l in lines if not l.lstrip().startswith("#"))
