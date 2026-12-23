#!/usr/bin/env python3
"""Builds deliverables/ from what the team proved, and checks it. Run after each finding; never edit deliverables/ by hand.

    python3 kit/tools/assemble.py            # rebuild, and say what is wrong with any finding
    python3 kit/tools/assemble.py --final    # also exit 1 while something is wrong or unread

It reads findings/*.json and objections/*.json (one file each, written by whoever proved it), areas.md,
suspects.md and the `fixes` branch of paper/. It writes deliverables/findings.json, report.md and fixes.patch.
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path.cwd()
OUT = ROOT / "deliverables"
SEVERITIES = ["critical", "high", "medium", "low"]
KINDS = ["error", "suggestion"]
CATEGORIES = ["writing", "ai-writing", "layout", "figure", "reference", "submission", "numbers", "code", "rerun", "theory", "citation", "novelty", "design", "integrity"]
MOST_SUGGESTIONS, MOST_OBJECTIONS, MOST_FIRST = 10, 5, 10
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
    return body.split("\n") if code == 0 else None


def squeeze(value):
    return re.sub(r"\s+", "", value)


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
        if bad:
            wrong.append(f"{path.relative_to(ROOT)}: " + "; ".join(bad))
        else:
            findings.append({**item, "suspect": path.stem})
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
            objections.append(item)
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
    OUT.mkdir(exist_ok=True)
    delivery = {"version": 1, "paper": {name: about.get(name) for name in ("source", "main", "sha256", "pages", "venue", "code", "pdf_given")}, **counts, "corrected_lines": words(diff), "findings": findings, "objections": objections[:MOST_OBJECTIONS], "areas": areas}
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
            lines += [f"- **{item['objection']}** ({item['where']}) {item['why']} *Your best answer:* {item['answer']}"]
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
