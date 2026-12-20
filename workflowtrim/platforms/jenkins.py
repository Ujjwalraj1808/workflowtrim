"""Jenkins (Jenkinsfile), experimental: not evaluated on a labelled data set, not part of the study.

Text analysis (comments and string contents ignored; shared libraries are not followed): S1 no `timeout`, S2
superseded builds not aborted, S7 `shallow: false`, S8 artifacts archived without `buildDiscarder`.
Repairs only insert lines into a declarative pipeline: S1 (with your own minutes), S2 (not when the file deploys
or waits for input), S8. There is no offline linter: validate with Jenkins' declarative linter."""
import re

from .base import BY_HAND, DEPLOY, Platform, insert_lines, minutes_for, only_inserted, smells_gone


def _code_only(text):
    """The Jenkinsfile with comments and string contents replaced by spaces; line numbers stay."""
    out, i, n = list(text), 0, len(text)

    def blank(a, b):
        for j in range(a, b):
            if out[j] != "\n":
                out[j] = " "
    while i < n:
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            blank(i, end)
            i = end
        elif text[i] in "'\"":
            quote = text[i] * 3 if text.startswith(text[i] * 3, i) else text[i]
            j = i + len(quote)
            while j < n and not text.startswith(quote, j):
                if len(quote) == 1 and text[j] == "\n":
                    break
                j += 2 if text[j] == "\\" else 1
            blank(i + len(quote), min(j, n))
            i = j + len(quote)
        else:
            i += 1
    return "".join(out)


def _pipeline_timeout(code):
    """True when a declarative pipeline has a `timeout` in its own `options { }` block (not a stage's or step's)."""
    start = re.search(r"\bpipeline\s*\{", code)
    depth, inside = 0, False
    for m in re.finditer(r"\boptions\s*\{|\btimeout\s*\(|\{|\}", code[start.end():]):
        t = m.group()
        if t == "}":
            depth -= 1
            inside = inside and depth > 0
            if depth < 0:
                break
        elif t.endswith("{"):
            inside = inside or (depth == 0 and t.startswith("options"))
            depth += 1
        elif inside:
            return True
    return False


def detect_jenkins(text):
    code = _code_only(text)
    start = re.search(r"\b(pipeline|node)\b\s*(\([^)]*\))?\s*\{", code)
    if not start:
        return None

    def line_of(match):
        return code.count("\n", 0, match.start()) + 1
    top = line_of(start)
    out = []
    any_timeout = re.search(r"\btimeout\s*\(", code)
    declarative = start.group(1) == "pipeline"
    if not (_pipeline_timeout(code) if declarative else any_timeout):
        message = "no `timeout`: a hung build holds its executor until someone aborts it"
        if any_timeout:
            message = "no pipeline-level `timeout`: the ones on steps or stages do not cover the rest of the build"
        out.append(("S1", "pipeline", message, top))
    if not re.search(r"\babortPrevious\s*:\s*true|\bmilestone\b", code):
        out.append(("S2", "pipeline", "superseded builds are not aborted (no `disableConcurrentBuilds"
                                      "(abortPrevious: true)`)", top))
    shallow = re.search(r"\bshallow\s*:\s*false", code)
    if shallow:
        out.append(("S7", "checkout", "`shallow: false` clones the entire history", line_of(shallow)))
    archive = re.search(r"\barchiveArtifacts\b", code)
    if archive and not re.search(r"\bbuildDiscarder\b", code):
        out.append(("S8", "archiveArtifacts", "artifacts are archived without `buildDiscarder`: they are kept until "
                                              "the job's own settings delete old builds", line_of(archive)))
    return out


def repair_jenkins(text, timeout=None):
    found = detect_jenkins(text)
    if not found:
        return text, [], []
    code = _code_only(text)
    lines = text.splitlines()
    code_lines = code.splitlines()
    left, options = [], []
    start = re.search(r"\bpipeline\s*\{", code)
    for smell, loc, _, _ in found:
        if smell in BY_HAND:
            left.append((smell, loc, BY_HAND[smell]))
        elif not start:
            left.append((smell, loc, "scripted pipeline: only declarative `pipeline { }` files are repaired"))
        elif smell == "S1":
            if minutes_for(timeout, None) is None:
                left.append((smell, loc, "give --timeout with minutes from your own build history"))
            else:
                options.append((smell, loc, f"timeout(time: {timeout}, unit: 'MINUTES')"))
        elif smell == "S2":
            if re.search(r"\bdisableConcurrentBuilds\b", code):
                left.append((smell, loc, "add `abortPrevious: true` to your `disableConcurrentBuilds` if safe"))
            elif DEPLOY.search(text):
                left.append((smell, loc, "the file looks like it deploys or waits for input: aborting could break it"))
            else:
                options.append((smell, loc, "disableConcurrentBuilds(abortPrevious: true)"))
        elif smell == "S8":
            options.append((smell, loc, "buildDiscarder(logRotator(artifactNumToKeepStr: '10'))"))
    if not options:
        return text, [], left

    def skip_all(reason):
        return text, [], left + [(s, loc, reason) for s, loc, _ in options]
    # the line that opens pipeline { }, and a pipeline-level options { } (brace depth 1), if any
    depth, block = 0, None
    for m in re.finditer(r"\boptions\s*\{|\{|\}", code[start.end():]):
        found_text = m.group()
        if found_text == "}":
            depth -= 1
            if depth < 0:
                break
        else:
            if found_text.startswith("options") and depth == 0:
                block = start.end() + m.end() - 1
            depth += 1
    brace = block if block is not None else start.end() - 1
    at = code.count("\n", 0, brace)
    if code_lines[at].rstrip() != code_lines[at][: brace - (code.rfind("\n", 0, brace) + 1) + 1]:
        return skip_all("the opening `{` is followed by code on the same line")
    base = re.match(r"\s*", lines[at]).group()
    step = "    "
    for following in lines[at + 1:]:
        indent = re.match(r"\s*", following).group()
        if following.strip() and len(indent) > len(base):
            step = indent[len(base):]
            break
    if block is not None:
        new = [base + step + o for _, _, o in options]
    else:
        new = [base + step + "options {"] + [base + step * 2 + o for _, _, o in options] + [base + step + "}"]
    return insert_lines(text, {at + 1: new}), [(s, loc) for s, loc, _ in options], left


def check_jenkins(original, fixed, applied):
    code = _code_only(fixed)
    return {"braces_balanced": code.count("{") == code.count("}"),
            "only_lines_added": only_inserted(original, fixed),
            "smells_gone": smells_gone(detect_jenkins(fixed), applied)}


class Jenkins(Platform):
    key, name, filename, linter = "jenkins", "Jenkins", "Jenkinsfile", "Jenkins declarative linter"

    def detect(self, text):
        return detect_jenkins(text)

    def repair(self, text, timeout=None, **_):
        return repair_jenkins(text, timeout=timeout if isinstance(timeout, int) else None)

    def check(self, original, fixed, applied):
        return check_jenkins(original, fixed, applied)
