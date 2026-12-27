#!/usr/bin/env python3
"""Builds deliverables/ from the findings that stand, and checks it. board.py runs it; never edit deliverables/ by hand.

    python3 kit/tools/assemble.py            # rebuild, and say what is wrong with any finding
    python3 kit/tools/assemble.py --final    # also exit 1 while something is wrong or not written out

It reads findings/*.json and objections/*.json (one file each), views/*.md, board.jsonl, claims.json, areas.md and the
`fixes` branch of paper/. It writes deliverables/findings.json, report.md, source.json (the
files the proposed edits touch, as given) and fixes.patch.
"""
import collections, hashlib, json, math, re, shutil, subprocess, sys, tempfile
from pathlib import Path

import stands
from apply import clash, made
from stands import MOST_CLAIMS, VERDICTS

ROOT = Path.cwd()
OUT = ROOT / "deliverables"
SEVERITIES = ["critical", "high", "medium", "low"]
KINDS = ["error", "suggestion", "question"]
CATEGORIES = ["writing", "ai-writing", "layout", "figure", "reference", "submission", "numbers", "code", "rerun", "theory", "citation", "novelty", "design", "impact", "integrity", "defensive"]
MOST_SUGGESTIONS, MOST_OBJECTIONS, MOST_FIRST, MOST_EDITS = 10, 5, 10, 20
MOST_QUESTIONS, MOST_SEEN, MOST_LINES = 20, 2000, 32
# What an edit may touch: the paper's own text, no build file (`TEXT_FILE` in src/findings.ts).
EDITABLE = re.compile(r"(?i)^(?!.*/\.)paper/.+\.(tex|bib|bbl|sty|cls|bst|tikz|typ)$")
# What a page would not show of a line, or would show in another order than it is.
UNSEEN = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
# A delivered file is at most 2 MiB (3.5 MiB in all), and these go with it whole.
MOST_SOURCE = 1_500_000


# An area of the paper's own text, which its reader is written beside when it is printed.
TEXT = r"pages/p-\d+|paper/[^\s:;,]+:\d+-\d+"


def events():
    path = ROOT / "board.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()] if path.exists() else []


def board():
    """What was found, by id: who found it, what was said of it, who holds that it is not so, and which problem it is part of."""
    items = {}
    for event in events():
        if "add" in event:
            items[event["add"]] = {"by": event["by"], "text": event["text"], "kind": event.get("kind"), "severity": event.get("severity"), "sort": event.get("sort"), "finders": [event["by"]], "said": [], "in": None}
        elif "on" in event:
            items[event["on"]]["said"].append({name: event[name] for name in ("by", "holds", "said")})
        elif "same" in event:
            first, *rest = event["same"]
            first = items[first]["in"] or first
            for name in rest:
                if name != first and not items[name]["in"]:
                    items[name]["in"] = first
                    items[first]["finders"] += [each for each in items[name]["finders"] if each not in items[first]["finders"]]
                    items[first]["said"] += items[name]["said"]
                    # What the first does not say of itself, one of those joined under it may.
                    if not items[first]["kind"]:
                        items[first].update({each: items[name][each] for each in ("kind", "severity", "sort")})
                    for other in items.values():
                        other["in"] = first if other["in"] == name else other["in"]
    for item in items.values():
        last = {each["by"]: each for each in item["said"] if each["holds"] is not None}
        item["withdrawn"] = item["by"] in last and not last[item["by"]]["holds"]
        item["against"] = [each for who, each in last.items() if who != item["by"] and not each["holds"]]
        item["seen"] = [who for who in [*item["finders"][1:], *(who for who, each in last.items() if each["holds"])] if who != item["by"]]
    return items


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


def as_it_stands(item):
    """A finding not yet written out in full, as it is delivered should the run be stopped now; None where it does not even say what is wrong and what to do."""
    if not all(text(item.get(name), most) for name, most in (("title", 160), ("summary", 1200), ("fix", 2000))) or item.get("severity") not in SEVERITIES or item.get("kind") not in KINDS:
        return None
    proof, quote = item.get("proof"), item.get("quote")
    return {"file": None, "line": None, "page": None, **item,
            "category": item["category"] if item.get("category") in CATEGORIES else "design",
            "consequence": item["consequence"] if text(item.get("consequence"), 200) else None,
            "quote": [line for line in quote if isinstance(line, str)][:30] if isinstance(quote, list) else [],
            "proof": proof if isinstance(proof, dict) and text(proof.get("how"), 1000) and text(proof.get("output"), 6000) else {"how": "the reviewer's reading", "output": item["summary"]}}


FIX = re.compile(r"\bFix: +(?=\S)")
ALONE = "One reviewer saw this and no other checked it."


def whole(seen):
    """Whether a line says by itself all that a finding needs: its kind, how grave it is, where, what is wrong, and what puts it right."""
    return bool(seen["kind"] and seen["severity"] and " — " in seen["text"] and FIX.search(seen["text"]))


def as_a_line(seen):
    """A finding as its line on the board says it: <where> — <what is wrong and why>. Fix: <what puts it right>"""
    said = seen["text"]
    where, _, rest = said.partition(" — ")
    rest = rest.strip() if rest.strip() and len(where) <= 160 else said
    page = re.match(r"\W*pp?\. ?(\d{1,4})\b", where)
    cut = list(FIX.finditer(rest))
    what, fix = (rest[:cut[-1].start()].strip(), rest[cut[-1].end():].strip()) if cut else (rest, "")
    title = re.split(r"(?<=[.;:])\s", what)[0]
    page = int(page[1]) if page else None
    return {"severity": seen["severity"] or "medium", "kind": seen["sort"] or "error", "category": seen["kind"] or "design", "title": title.rstrip(".;:") if len(title) <= 160 else title[:157].rsplit(" ", 1)[0] + "…", "file": None, "line": None, "page": page, "quote": quoted(what, page),
            "summary": (f"{where} — {what}" if cut and rest != said else said)[:1200], "consequence": None, "fix": fix[:2000] or "What its reviewer wrote says it; it was not written out further.", "proof": {"how": "the reviewer's reading", "output": said[:6000]}, "edits": []}


def quoted(said, page):
    """The words of the paper a line gives in quotation marks, where they stand on its page: a page marks them there."""
    held = ROOT / "pages" / f"p-{page:02d}.txt" if page else None
    there = squeeze(held.read_text(encoding="utf-8", errors="replace")).lower() if held and held.exists() else ""
    return next(([each] for each in re.findall(r"[“\"]([^”\"]{12,400})[”\"]", said) if squeeze(each).lower() in there), []) if there else []


def problems(item, pages):
    """What is wrong with one finding, in words its author can act on."""
    wrong = []
    if item.get("severity") not in SEVERITIES:
        wrong.append(f"severity is one of {', '.join(SEVERITIES)}")
    if item.get("kind") not in KINDS:
        wrong.append("kind is error, suggestion or question")
    if item.get("category") not in CATEGORIES:
        wrong.append(f"category is one of {', '.join(CATEGORIES)}")
    for name, most in (("title", 160), ("summary", 1200), ("fix", 2000)):
        if not text(item.get(name), most):
            wrong.append(f"{name} is text of at most {most} characters")
    if item.get("severity") != "low" and item.get("kind") != "question" and not text(item.get("consequence"), 200):
        wrong.append("a finding above low has a consequence of at most 200 characters")
    if item.get("kind") == "suggestion" and item.get("severity") in ("critical", "high"):
        wrong.append("a suggestion is medium at most")
    proof = item.get("proof")
    if not isinstance(proof, dict) or not text(proof.get("how"), 1000) or not text(proof.get("output"), 6000):
        wrong.append("proof needs how (the command run, or what was compared) and output (what it showed)")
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


def weighed(said):
    """The words of each suspect, {id: set}, and what a word weighs: the fewer say it, the more."""
    held = {name: words_in(line) for name, line in said.items()}
    many = collections.Counter(word for each in held.values() for word in each)
    return held, {word: math.log((len(said) + 1) / count) for word, count in many.items()}


def words_in(line):
    return set(re.findall(r"\d+(?:\.\d+)?|[^\W\d_]{4,}", str(line).lower()))


def words(diff):
    """How many lines the patch corrects."""
    return sum(1 for line in diff.split("\n") if line.startswith("+") and not line.startswith("+++"))


def main():
    wrong, findings, objections, questions, asked = [], [], [], [], set()
    items = board()
    about = {}
    try:
        about = json.loads((ROOT / "checks" / "paper.json").read_text())
    except (OSError, ValueError):
        wrong.append("checks/paper.json is missing: run kit/tools/prepare.py first")
    written = {}
    for path, item in held("findings"):
        bad = ["not a JSON object"] if item is None else problems(item, about.get("pages"))
        unmade = [] if item is None else edit_problems(item)
        seen = items.get(path.stem)
        if bad + unmade and not (seen and (seen["in"] or seen["withdrawn"])):
            wrong.append(f"{path.relative_to(ROOT)}: " + "; ".join(bad + unmade))
        if not seen:
            wrong.append(f"{path.relative_to(ROOT)}: the board has no {path.stem}; a finding is named by its line there")
        elif item := as_it_stands(item or {}):
            written[path.stem] = item, unmade
    # Every line that stands is delivered: as it was written out, else as a line joined in it was, else as it is on the board. The run may be stopped at any moment.
    for name, seen in items.items():
        if seen["in"] or seen["withdrawn"]:
            continue
        item, unmade = next((written[each] for each in [name, *(other for other, one in items.items() if one["in"] == name)] if each in written), (as_a_line(seen), []))
        if item["kind"] == "question":
            asked.add(name)
            questions.append({"question": f"{item['title']}. {item['summary']}"[:600], "needs": item["fix"][:600]})
        else:
            # It is delivered though its change is not right yet.
            findings.append({**item, "found_by": seen["by"], "proved_by": seen["seen"][0] if seen["seen"] else None, "against": [{"by": each["by"], "why": each["said"][:600]} for each in seen["against"]], "edits": [] if unmade else item["edits"], "suspect": name,
                             # What was written on the board, as it was written: nothing that was said is lost on the way.
                             "lines": [{"by": each["by"], "text": each["text"][:1500]} for other, each in items.items() if name in (other, each["in"])][:MOST_LINES]})
    # Of two as grave, the one that more of them found, each by themselves, comes first.
    findings.sort(key=lambda item: (SEVERITIES.index(item["severity"]), KINDS.index(item["kind"]), -len(items[item["suspect"]]["finders"]), item["suspect"]))
    suggestions = [item for item in findings if item["kind"] == "suggestion"]
    if len(suggestions) > MOST_SUGGESTIONS:
        wrong.append(f"{len(suggestions)} suggestions: keep the {MOST_SUGGESTIONS} most useful and dismiss the rest")
    for number, item in enumerate(findings, 1):
        item["id"] = f"F-{number:02d}"
    for path, item in held("objections"):
        if item is None or not all(text(item.get(name), 1000) for name in ("objection", "why", "answer", "where")):
            wrong.append(f"{path.relative_to(ROOT)}: an objection has objection, why, answer and where")
        else:
            objections.append({"agreed_by": [], **item, **{name: item[name] if text(item.get(name), 1000) else None for name in ("criterion", "advice")}})
    if len(objections) > MOST_OBJECTIONS:
        wrong.append(f"{len(objections)} objections: keep {MOST_OBJECTIONS}")
    claims = []
    stated = ROOT / "claims.json"
    try:
        listed = json.loads(stated.read_text(encoding="utf-8")) if stated.exists() else []
    except ValueError:
        listed = None
    known = {item["suspect"] for item in findings}
    if not stated.exists():
        listed = [{name: item[name][:most] for name, most in (("claim", 300), ("where", 200), ("verdict", 9), ("because", 600))} | {"findings": item["findings"]} for item in stands.claims(events(), items).values() if item["verdict"]]
    for item in listed if isinstance(listed, list) else [None]:
        if isinstance(item, dict) and isinstance(item.get("findings"), list):
            item["findings"] = list(dict.fromkeys(items[name]["in"] or name if name in items else name for name in map(str, item["findings"])))
        if not isinstance(item, dict) or not all(text(item.get(name), most) for name, most in (("claim", 300), ("where", 200), ("because", 600))) or item.get("verdict") not in VERDICTS or not isinstance(item.get("findings", []), list):
            wrong.append("claims.json: a list of claim, where, because, findings and a verdict of " + ", ".join(VERDICTS))
        elif item["verdict"] != "holds" and not known & set(map(str, item.get("findings", []))):
            wrong.append(f"claims: “{item['claim'][:60]}” does not hold, and no finding is named that says why")
        else:
            claims.append({**{name: item[name] for name in ("claim", "where", "verdict", "because")}, "findings": [name for name in item.get("findings", []) if name in known]})
    if len(claims) > MOST_CLAIMS:
        wrong.append(f"{len(claims)} claims: keep the {MOST_CLAIMS} the paper rests on")
    if "--final" in sys.argv and not listed:
        wrong.append("nobody has said which of the paper's claims hold (board.py claim)")
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in (ROOT / "areas.md").read_text(encoding="utf-8").split("\n") if line.startswith("|")] if (ROOT / "areas.md").exists() else []
    areas = [{"area": row[0][:160], "where": row[1][:200], "readers": ", ".join(name.strip() for name in row[2].split(",") if name.strip() and not name.strip().endswith("…"))[:200], "checked": row[3][:400] if len(row) > 3 else ""} for row in rows[2:] if len(row) >= 3]
    # What nobody opened is said in the report, and nobody is sent there.
    unread = [area["area"] for area in areas if not area["readers"] and re.fullmatch(TEXT, area["where"])]
    areas = [area for area in areas if area["readers"] or area["area"] in unread]
    diff = patch(wrong)
    alone = [item for item in items.values() if not item["in"]]
    unwritten = [name for name, item in items.items() if not item["in"] and not item["withdrawn"] and not whole(item) and not (ROOT / "findings" / f"{name}.json").exists()]
    done = known - set(unwritten)
    counts = {"suspected": len(alone), "dismissed": sum(item["withdrawn"] for item in alone)}
    views = [{"by": path.stem, "view": path.read_text(encoding="utf-8", errors="replace").strip()[:6000]} for path in sorted((ROOT / "views").glob("*.md"))]
    # Where a finding rewrites the words of a small correction, the finding's own edit stands and the correction is left out.
    source, small = sources(findings, corrections() if diff else [], wrong)
    every = [edit for item in findings for edit in item["edits"]] + small
    if "--final" in sys.argv and not wrong and not compiles(every, about.get("main")):
        wrong.append("the paper no longer compiles with every edit made: correct the edit that breaks it (checks/build.md says it compiled before)")
    OUT.mkdir(exist_ok=True)
    (OUT / "source.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    # What a page draws while the reviewers work: who found what and when, and what became of it.
    ended = {event["on"]: event.get("at") for event in events() if event.get("holds") is False}
    ended.update({name: round((ROOT / "findings" / f"{name}.json").stat().st_mtime) for name in done if (ROOT / "findings" / f"{name}.json").exists()})
    seen = [{"id": event["add"], "by": event["by"], "at": event.get("at"), "text": event["text"][:200], "state": "joined" if (item := items[event["add"]])["in"] else "withdrawn" if item["withdrawn"] else "written" if event["add"] in done | asked else "open", "settled": ended.get(event["add"])} for event in events() if "add" in event]
    # What `--final` finds not done yet, in the file too: whoever judges the review sees the files, not what a command printed.
    unfinished = None
    if "--final" in sys.argv:
        late = [f"checks/{name}" for name in ("references.md", "pictures.md") if (ROOT / "checks" / name).exists() and (ROOT / "checks" / name).read_text(encoding="utf-8", errors="replace").startswith("Still being")]
        unfinished = [f"WRONG  {each}" for each in wrong] + [f"OPEN   {name} does not say its kind, how grave it is, or its Fix, and has no findings/{name}.json" for name in unwritten] + [f"OPEN   {name} is still being made" for name in late]
    delivery = {"version": 1, **({} if unfinished is None else {"unfinished": unfinished}), "paper": {name: about.get(name) for name in ("source", "main", "sha256", "pages", "venue", "code", "pdf_given", "commit")}, **counts, "board": seen[:MOST_SEEN], "views": views, "corrected_lines": words(diff), "corrections": small, "findings": findings, "objections": objections[:MOST_OBJECTIONS], "claims": claims[:MOST_CLAIMS], "questions": questions[:MOST_QUESTIONS], "areas": areas}
    (OUT / "findings.json").write_text(json.dumps(delivery, ensure_ascii=False, indent=1), encoding="utf-8")
    if diff:
        (OUT / "fixes.patch").write_text(diff, encoding="utf-8")
    else:
        (OUT / "fixes.patch").unlink(missing_ok=True)
    (OUT / "report.md").write_text(report(delivery, bool(diff)), encoding="utf-8")
    print(f"{len(findings)} findings, {len(objections)} objections, {counts['dismissed']} withdrawn, {words(diff)} lines corrected in fixes.patch.")
    for each in [f"WRONG  {each}" for each in wrong] if unfinished is None else unfinished:
        print(each)
    if unfinished:
        sys.exit(1)


def report(delivery, patched):
    findings = delivery["findings"]
    first = [item for item in findings if item["severity"] != "low" and item["kind"] == "error"][:MOST_FIRST]
    small = [item for item in findings if item["severity"] == "low"]
    rest = [item for item in findings if item not in first and item not in small]
    serious = sum(item["severity"] in ("critical", "high") for item in findings)
    more = len(findings) - len(small) - serious
    of = lambda count, one, many: f"{count} {one if count == 1 else many}"
    said = [of(serious, "serious problem", "serious problems") if serious else "", f"{more} more to fix before you submit" if serious and more else of(more, "thing to fix before you submit", "things to fix before you submit") if more else "", of(len(small), "smaller thing", "smaller things") if small else ""]
    place = lambda item: ", ".join(filter(None, [f"page {item['page']}" if item.get("page") else None, f"`{item['file']}:{item.get('line')}`" if item.get("file") else None])) or "the whole paper"
    short = lambda item: f"- {item['id']} · {'suggestion' if item['kind'] == 'suggestion' else item['severity']} · {item['title']} ({place(item)}). {item['fix']}" + ("" if item["proved_by"] or item["against"] else f" *{ALONE}*")
    lines = ["# Paper review", "", ", ".join(filter(None, said)) + "." if findings else "Nothing found that you have to change.", ""]
    if delivery["claims"]:
        holding = sum(1 for item in delivery["claims"] if item["verdict"] == "holds")
        lines += ["## What the paper claims", "", f"{holding} of {len(delivery['claims'])} hold as written.", ""]
        lines += [f"- **{ {'holds': 'Holds', 'partly': 'Holds in part', 'fails': 'Does not hold'}[item['verdict']]}.** {item['claim']} ({item['where']}) {item['because']}" for item in delivery["claims"]] + [""]
    if delivery["views"]:
        lines += ["## How the reviewers read it", ""]
        for number, item in enumerate(delivery["views"], 1):
            lines += [f"**Reviewer {number}.** {item['view']}", ""]
    lines += ["## Fix before you submit", ""]
    for item in first:
        lines += [f"### {item['id']} · {item['severity']} · {item['title']}", "", f"{place(item)}. {item['consequence'] or item['summary']}", "", f"**Fix.** {item['fix']}", ""]
        for each in item["against"]:
            lines += [f"*Another reviewer does not agree:* {each['why']}", ""]
        if not item["proved_by"] and not item["against"]:
            lines += [f"*{ALONE}*", ""]
    if not first:
        lines += ["Nothing found that has to change before you submit.", ""]
    if delivery["objections"]:
        lines += ["## What a reviewer may object to", "", "Judgments, not findings.", ""]
        for item in delivery["objections"]:
            lines += [f"- **{item['objection']}** ({item['where']}) {item['why']} *Your best answer:* {item['answer']}" + (f" *Before you submit:* {item['advice']}" if item["advice"] else "")]
        lines += [""]
    if rest:
        lines += ["## The rest", "", *map(short, rest), ""]
    if small:
        lines += ["## Smaller things", "", *map(short, small), ""]
    if delivery["questions"]:
        lines += ["## Questions this review could not settle", ""] + [f"- {item['question']} *What would settle it:* {item['needs']}" for item in delivery["questions"]] + [""]
    if findings:
        lines += ["## In the reviewers' own words", ""] + [f"- {item['id']} · {each['by']}: {each['text']}" for item in findings for each in item["lines"]] + [""]
    if patched:
        lines += [f"`fixes.patch` corrects {delivery['corrected_lines']} lines of small errors. Apply it in the source's folder with `git apply fixes.patch`, or `patch -p1 < fixes.patch`.", ""]
    lines += ["## What was read", "", f"{delivery['suspected']} raised, {len(findings)} stand, {delivery['dismissed']} withdrawn.", "", "| Area | Readers | What was checked |", "| --- | --- | --- |"]
    lines += [f"| {area['area']} | {area['readers'] or 'not read'} | {area['checked']} |" for area in delivery["areas"]]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
