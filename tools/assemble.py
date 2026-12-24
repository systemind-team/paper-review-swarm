#!/usr/bin/env python3
"""Builds deliverables/ from what the team proved, and checks it. Run after each finding; never edit deliverables/ by hand.

    python3 kit/tools/assemble.py            # rebuild, and say what is wrong with any finding
    python3 kit/tools/assemble.py --final    # also exit 1 while something is wrong or unread

It reads findings/*.json and objections/*.json (one file each, written by whoever proved it), areas.md,
suspects.md and the `fixes` branch of paper/. It writes deliverables/findings.json, report.md, source.json (the
files the proposed edits touch, as given) and fixes.patch.
"""
import hashlib, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

from apply import clash, made

ROOT = Path.cwd()
OUT = ROOT / "deliverables"
SEVERITIES = ["critical", "high", "medium", "low"]
KINDS = ["error", "suggestion"]
CATEGORIES = ["writing", "ai-writing", "layout", "figure", "reference", "submission", "numbers", "code", "rerun", "theory", "citation", "novelty", "design", "impact", "integrity"]
MOST_SUGGESTIONS, MOST_OBJECTIONS, MOST_FIRST, MOST_EDITS = 10, 5, 10, 20
# What an edit may touch: the paper's own text, no build file (`TEXT_FILE` in src/findings.ts).
EDITABLE = re.compile(r"(?i)^(?!.*/\.)paper/.+\.(tex|bib|bbl|sty|cls|bst|tikz|typ)$")
# What a page would not show of a line, or would show in another order than it is.
UNSEEN = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
# A delivered file is at most 2 MiB (3.5 MiB in all), and these go with it whole.
MOST_SOURCE = 1_500_000
SUSPECT = re.compile(r"\b(SUSPECT|PROVED|DISMISSED)\s+([A-Za-z]+(?:-[A-Za-z]+)*-\d{1,3}-\d{1,4})\b")


def git(*command):
    done = subprocess.run(["git", "-C", str(ROOT / "paper"), *command], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def text(value, most):
    return isinstance(value, str) and 0 < len(value.strip()) and len(value) <= most


def as_given(name):
    """A source file's lines as the authors gave them, whatever the working tree holds now."""
    if not isinstance(name, str) or not name.startswith("paper/") or ".." in name.split("/"):
        return None
    code, body = git("show", f"given:{name[6:]}")
    # Lines end one way here, whichever way the file ends them: LaTeX reads both.
    return body.replace("\r\n", "\n").split("\n") if code == 0 else None


def squeeze(value):
    return re.sub(r"\s+", "", value)


def edit_problems(item):
    """What is wrong with a finding's edits. Lines quoted with other spacing than the source's are set to the source's."""
    edits = item.setdefault("edits", [])
    if not isinstance(edits, list) or len(edits) > MOST_EDITS:
        return [f"edits is a list of at most {MOST_EDITS}"]
    wrong = []
    for edit in edits:
        said = isinstance(edit, dict) and isinstance(edit.get("line"), int) and all(isinstance(edit.get(side), list) and len(edit[side]) <= 200 and all(isinstance(line, str) and len(line) <= 20_000 and "\n" not in line and "\r" not in line for line in edit[side]) for side in ("old", "new"))
        lines = as_given(edit.get("file")) if said else None
        if lines is None:
            wrong.append('an edit is {"file": "paper/…", "line": n, "old": [lines as given], "new": [lines]}, of a file of the paper as given')
            continue
        start, old = edit["line"], edit["old"]
        there = lines[start - 1:start - 1 + len(old)] if start >= 1 else []
        if start < 1 or start > len(lines) or [squeeze(line) for line in there] != [squeeze(line) for line in old]:
            wrong.append(f"an edit's old lines are not what {edit['file']} says at line {start}: copy them whole")
        elif any("\ufffd" in line for line in lines):
            wrong.append(f"{edit['file']} is not UTF-8, so it takes no edits: say the change in fix")
        elif not EDITABLE.search(edit["file"]):
            wrong.append(f"{edit['file']} is not the paper's text: only that is edited")
        elif any(UNSEEN.search(line) for line in edit["new"]):
            wrong.append("a new line holds a character nobody can see")
        elif there and start - 1 + len(there) == len(lines) and lines[-1] == "":
            # The empty piece after a file's last newline is no line of it, so it is not replaced.
            there = there[:-1]
            edit["new"] = edit["new"][:-1] if edit["new"][-1:] == [""] else edit["new"]
        if there == edit["new"]:
            wrong.append("an edit changes nothing")
        edit["old"] = there
    return wrong


def corrections():
    """The `fixes` branch as edits, so the page offers the small corrections beside the findings' own changes."""
    edits, name, edit = [], None, None
    _, diff = git("-c", "core.quotePath=false", "diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames", "given", "fixes")
    for line in diff.split("\n"):
        cut = re.match(r"@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@", line)
        if line.startswith("diff --git"):
            name, edit = None, None
        elif edit is None and line.startswith("--- "):
            name = line[6:].rstrip("\t") if line.startswith("--- a/") else None
        elif cut and name:
            edit = {"file": f"paper/{name}", "line": int(cut[1]) + (1 if cut[2] == "0" else 0), "old": [], "new": []}
            edits.append(edit)
        elif edit and line[:1] in "-+" and line:
            edit["old" if line[0] == "-" else "new"].append(line[1:].rstrip("\r"))
    # What cannot be offered as a change stays in fixes.patch.
    offered = {name: EDITABLE.search(name) and not any("\ufffd" in line for line in as_given(name) or ["\ufffd"]) for name in {edit["file"] for edit in edits}}
    return [edit for edit in edits if offered[edit["file"]] and not any(UNSEEN.search(line) for line in edit["new"]) and all(len(line) <= 20_000 for line in edit["old"] + edit["new"])]


def sources(findings, small, wrong):
    """The files the edits touch, as given, and the small corrections that are left. Two edits of the same words are never both delivered, nor the edits of files too large to go with them."""
    held, used = {}, 0
    for name in sorted({edit["file"] for edit in [edit for item in findings for edit in item["edits"]] + small}, key=lambda name: (sum(map(len, as_given(name))), name)):
        body = "\n".join(as_given(name))
        used += len(json.dumps(body, ensure_ascii=False).encode())
        if used <= MOST_SOURCE:
            held[name] = body
        else:
            print(f"NOTE   {name} is too large to offer changes in: say them in fix, and correct small errors on fixes")
    taken = []
    for item in findings:
        for index, edit in enumerate(item["edits"]):
            other = next((name for name, against in taken + [(item["id"], each) for each in item["edits"][:index]] if clash(edit, against)), None)
            if other:
                wrong.append(f"{item['id']} ({edit['file']}:{edit['line']}) and {other} change the same words: give the change to one of them")
                item["edits"] = []
                break
        if any(edit["file"] not in held for edit in item["edits"]):
            item["edits"] = []
        taken += [(item["id"], edit) for edit in item["edits"]]
    small = [edit for edit in small if edit["file"] in held and not any(clash(edit, against) for _, against in taken)]
    touched = {edit["file"] for edit in [edit for _, edit in taken] + small}
    return {name: body for name, body in sorted(held.items()) if name in touched}, small


def compiles(edits, main):
    """Whether the paper still compiles with every edit made. True where that cannot be told here."""
    tool, build = ROOT / ".tools" / "tectonic", ROOT / "checks" / "build.md"
    tool = tool if tool.exists() else shutil.which("tectonic")
    if not edits or not main or not tool or not build.exists() or not re.match(r"Compiles here \([^)]*\): yes", build.read_text(encoding="utf-8")):
        return True
    seen = ROOT / "checks" / "edited.json"
    key = hashlib.sha256(json.dumps(edits, sort_keys=True).encode()).hexdigest()
    if seen.exists() and json.loads(seen.read_text()).get("key") == key:
        return json.loads(seen.read_text())["ok"]
    names = {edit["file"] for edit in edits}

    def builds(changed):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "paper"
            shutil.copytree(ROOT / "paper", copy, ignore=shutil.ignore_patterns(".git"), symlinks=True)
            for name in names:
                (copy / name[6:]).write_text("\n".join(made(as_given(name), [each for each in changed if each["file"] == name])), encoding="utf-8")
            source = copy / main[6:]
            try:
                return subprocess.run([str(tool), "-X", "compile", "--untrusted", "--outdir", folder, str(source)], cwd=source.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=420).returncode == 0
            except subprocess.TimeoutExpired:
                return None

    # An edit is to blame only where the paper as given still compiles here now.
    ok = builds(edits) is not False or not builds([])
    seen.write_text(json.dumps({"key": key, "ok": ok}))
    return ok


def problems(item, pages):
    """What is wrong with one finding, in words its author can act on."""
    wrong = []
    if item.get("severity") not in SEVERITIES:
        wrong.append(f"severity is one of {', '.join(SEVERITIES)}")
    if item.get("kind") not in KINDS:
        wrong.append("kind is error or suggestion")
    if item.get("category") not in CATEGORIES:
        wrong.append(f"category is one of {', '.join(CATEGORIES)}")
    for name, most in (("title", 160), ("summary", 1200), ("fix", 2000)):
        if not text(item.get(name), most):
            wrong.append(f"{name} is text of at most {most} characters")
    if item.get("severity") != "low" and not text(item.get("consequence"), 200):
        wrong.append("a finding above low has a consequence of at most 200 characters")
    if item.get("kind") == "suggestion" and item.get("severity") in ("critical", "high"):
        wrong.append("a suggestion is medium at most")
    proof = item.get("proof")
    if not isinstance(proof, dict) or not text(proof.get("how"), 1000) or not text(proof.get("output"), 6000):
        wrong.append("proof needs how (the command run, or what was compared) and output (what it showed)")
    if not text(item.get("found_by"), 40) or not text(item.get("proved_by"), 40):
        wrong.append("found_by and proved_by are seat names")
    elif item["found_by"] == item["proved_by"]:
        wrong.append("nobody proves their own suspect")
    page = item.get("page")
    if page is not None and not (isinstance(page, int) and 1 <= page <= (pages or 10_000)):
        wrong.append("page is a page number of paper.pdf, or null")
    quote = item.get("quote")
    if not isinstance(quote, list) or len(quote) > 30 or not all(isinstance(line, str) and len(line) <= 4000 for line in quote):
        wrong.append("quote is a list of at most 30 lines copied exactly")
    elif item.get("file"):
        lines, line = as_given(item["file"]), item.get("line")
        if str(item["file"]).startswith("paper/"):
            if lines is None:
                wrong.append(f"{item['file']} is not in the paper as given")
            elif not isinstance(line, int) or not 1 <= line <= len(lines):
                wrong.append(f"line is a line of {item['file']}, which has {len(lines)}")
            elif not quote:
                wrong.append("quote the lines, starting at line")
            else:
                there = [squeeze(each) for each in lines[line - 1:line - 1 + len(quote)]]
                if [squeeze(each) for each in quote] != there and squeeze("".join(quote)) not in "".join(there):
                    wrong.append(f"quote is not what {item['file']} says at line {line}: it says “{lines[line - 1][:100]}”")
        elif str(item["file"]).startswith("supplementary/") and not (ROOT / str(item["file"])).is_file():
            wrong.append(f"{item['file']} is not among the supplementary files")
    elif quote and isinstance(page, int):
        held = ROOT / "pages" / f"p-{page:02d}.txt"
        if held.exists() and squeeze("".join(quote)).lower() not in squeeze(held.read_text(encoding="utf-8", errors="replace")).lower():
            wrong.append(f"quote is not in the text of page {page} (pages/{held.name}); copy it from there")
    return wrong


def held(folder):
    for path in sorted((ROOT / folder).glob("*.json")):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            yield path, value if isinstance(value, dict) else None
        except (ValueError, OSError):
            yield path, None


def patch(wrong):
    """The small corrections: the difference between the paper as given and the `fixes` branch, applied and compiled by nobody yet."""
    if not (ROOT / "paper" / ".git").exists():
        return ""
    _, diff = git("diff", "--no-color", "--no-ext-diff", "given", "fixes")
    if not diff.strip():
        return ""
    if re.search(r"(?m)^(?:deleted file|new file|Binary files|rename )", diff):
        wrong.append("fixes adds, removes or renames a file: it only corrects lines")
    return diff


def words(diff):
    """How many lines the patch corrects."""
    return sum(1 for line in diff.split("\n") if line.startswith("+") and not line.startswith("+++"))


def main():
    wrong, findings, objections = [], [], []
    about = {}
    try:
        about = json.loads((ROOT / "checks" / "paper.json").read_text())
    except (OSError, ValueError):
        wrong.append("checks/paper.json is missing: run kit/tools/prepare.py first")
    for path, item in held("findings"):
        bad = ["not a JSON object"] if item is None else problems(item, about.get("pages"))
        unmade = [] if item is None else edit_problems(item)
        if bad + unmade:
            wrong.append(f"{path.relative_to(ROOT)}: " + "; ".join(bad + unmade))
        if not bad:
            # What was proved is delivered though its change is not right yet: the run may be stopped before it is.
            findings.append({**item, "edits": [] if unmade else item["edits"], "suspect": path.stem})
    findings.sort(key=lambda item: (SEVERITIES.index(item["severity"]), KINDS.index(item["kind"]), item["suspect"]))
    suggestions = [item for item in findings if item["kind"] == "suggestion"]
    if len(suggestions) > MOST_SUGGESTIONS:
        wrong.append(f"{len(suggestions)} suggestions: keep the {MOST_SUGGESTIONS} most useful and dismiss the rest")
    for number, item in enumerate(findings, 1):
        item["id"] = f"F-{number:02d}"
    for path, item in held("objections"):
        if item is None or not all(text(item.get(name), 1000) for name in ("objection", "why", "answer", "where")) or not isinstance(item.get("agreed_by"), list) or len(set(map(str, item["agreed_by"]))) < 2:
            wrong.append(f"{path.relative_to(ROOT)}: an objection has objection, why, answer, where and agreed_by with two seats")
        else:
            objections.append({**item, **{name: item[name] if text(item.get(name), 1000) else None for name in ("criterion", "advice")}})
    if len(objections) > MOST_OBJECTIONS:
        wrong.append(f"{len(objections)} objections: keep {MOST_OBJECTIONS}")
    settled = {}
    ledger = ROOT / "suspects.md"
    for word, name in SUSPECT.findall(ledger.read_text(encoding="utf-8", errors="replace") if ledger.exists() else ""):
        settled[name] = word if word != "SUSPECT" else settled.get(name, word)
    waiting = sorted(name for name, word in settled.items() if word == "SUSPECT")
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in (ROOT / "areas.md").read_text(encoding="utf-8").split("\n") if line.startswith("|")] if (ROOT / "areas.md").exists() else []
    areas = [{"area": row[0][:160], "where": row[1][:200], "readers": row[2][:200]} for row in rows[2:] if len(row) >= 3]
    unread = [area["area"] for area in areas if not area["readers"]]
    diff = patch(wrong)
    counts = {"suspected": max(len(settled), len(findings)), "dismissed": sum(1 for word in settled.values() if word == "DISMISSED")}
    # Where a finding rewrites the words of a small correction, the finding's own edit stands and the correction is left out.
    source, small = sources(findings, corrections() if diff else [], wrong)
    every = [edit for item in findings for edit in item["edits"]] + small
    if "--final" in sys.argv and not wrong and not compiles(every, about.get("main")):
        wrong.append("the paper no longer compiles with every edit made: correct the edit that breaks it (checks/build.md says it compiled before)")
    OUT.mkdir(exist_ok=True)
    (OUT / "source.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    delivery = {"version": 1, "paper": {name: about.get(name) for name in ("source", "main", "sha256", "pages", "venue", "code", "pdf_given", "commit")}, **counts, "corrected_lines": words(diff), "corrections": small, "findings": findings, "objections": objections[:MOST_OBJECTIONS], "areas": areas}
    (OUT / "findings.json").write_text(json.dumps(delivery, ensure_ascii=False, indent=1), encoding="utf-8")
    if diff:
        (OUT / "fixes.patch").write_text(diff, encoding="utf-8")
    else:
        (OUT / "fixes.patch").unlink(missing_ok=True)
    (OUT / "report.md").write_text(report(delivery, bool(diff)), encoding="utf-8")
    print(f"{len(findings)} findings, {len(objections)} objections, {counts['dismissed']} dismissed, {len(waiting)} suspects waiting for a proof, {len(unread)} of {len(areas)} areas unread, {words(diff)} lines corrected in fixes.patch.")
    for each in wrong:
        print(f"WRONG  {each}")
    if "--final" in sys.argv:
        for name in waiting:
            print(f"OPEN   {name} is neither PROVED nor DISMISSED in suspects.md")
        for area in unread:
            print(f"UNREAD {area}")
        if wrong or waiting or unread:
            sys.exit(1)


def report(delivery, patched):
    findings = delivery["findings"]
    first = [item for item in findings if item["severity"] != "low" and item["kind"] == "error"][:MOST_FIRST]
    rest = [item for item in findings if item not in first]
    place = lambda item: ", ".join(filter(None, [f"page {item['page']}" if item.get("page") else None, f"`{item['file']}:{item.get('line')}`" if item.get("file") else None])) or "the whole paper"
    lines = ["# Paper review", "", "## Fix before you submit", ""]
    for item in first:
        lines += [f"### {item['id']} · {item['severity']} · {item['title']}", "", f"{place(item)}. {item['consequence']}", "", f"**Fix.** {item['fix']}", ""]
    if not first:
        lines += ["Nothing found that has to change before you submit.", ""]
    if delivery["objections"]:
        lines += ["## What a reviewer may object to", "", "Judgments, not findings.", ""]
        for item in delivery["objections"]:
            lines += [f"- **{item['objection']}** ({item['where']}) {item['why']} *Your best answer:* {item['answer']}" + (f" *Before you submit:* {item['advice']}" if item["advice"] else "")]
        lines += [""]
    if rest:
        lines += ["## The rest", ""] + [f"- {item['id']} · {'suggestion' if item['kind'] == 'suggestion' else item['severity']} · {item['title']} ({place(item)}). {item['fix']}" for item in rest] + [""]
    if patched:
        lines += [f"`fixes.patch` corrects {delivery['corrected_lines']} lines of small errors. Apply it in the source's folder with `git apply fixes.patch`, or `patch -p1 < fixes.patch`.", ""]
    lines += ["## What was read", "", f"{delivery['suspected']} suspected, {len(findings)} proved, {delivery['dismissed']} dismissed.", "", "| Area | Readers |", "| --- | --- |"]
    lines += [f"| {area['area']} | {area['readers'] or 'not read'} |" for area in delivery["areas"]]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
