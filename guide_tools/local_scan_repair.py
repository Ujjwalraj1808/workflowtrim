"""Compatibility wrapper (v1.3 final). The local scan / repair preview now lives in the product CLI:

    python -m workflowtrim --file ci.yml --repair [--write] [--target-repo owner/name] [--branch main] [--timeout 15]

This script keeps the old command line of the Hinglish guide working:

    python guide_tools/local_scan_repair.py ci.yml --repo owner/name --branch main --timeout 15 [--write]

(`--repo` is mapped to `--target-repo`; `--repair` is implied.) The original file is never changed.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from workflowtrim.__main__ import main  # noqa: E402


def translate(argv):
    out = ["--repair"]
    it = iter(argv)
    for a in it:
        if a == "--repo":
            out += ["--target-repo", next(it, "")]
        elif a.startswith("--repo="):
            out += ["--target-repo", a.split("=", 1)[1]]
        elif a in ("--branch", "--timeout"):
            out += [a, next(it, "")]
        elif a.startswith("-"):
            out.append(a)
        else:
            out += ["--file", a]
    return out


if __name__ == "__main__":
    sys.exit(main(translate(sys.argv[1:])))
