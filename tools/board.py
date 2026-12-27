#!/usr/bin/env python3
"""What the reviewers have found and said of it, and the report as it stands.

    python3 kit/tools/board.py                everything new from the others since you last looked, and the report as it stands now
    python3 kit/tools/board.py add <<'EOF'    a line for each problem: [<kind> <severity>] <p. 4, or file.tex:120> — <what is wrong, the words or numbers that show it, and why>. Fix: <what puts it right>. Each gets its id
    python3 kit/tools/board.py claim <<'EOF'  a line for each: <a claim the paper rests on, in its own words> — <section or page>, which gets a number, or <c3> holds|partly|fails — <what carries it or breaks it, with the ids of the findings that say why>
    python3 kit/tools/board.py looked <<'EOF' a line for each: <kind> — <what you looked at and how>, where you looked and found nothing, so that the others know
    python3 kit/tools/board.py on <<'EOF'     a line for each: <id> — <a question, a doubt, an answer, what you found when you looked yourself>
    python3 kit/tools/board.py no <<'EOF'     a line for each: <id> — <why it does not hold>. Your own is withdrawn; another's stands with your objection beside it until one of you gives way
    python3 kit/tools/board.py yes <<'EOF'    a line for each: <id> — <what convinced you>. Takes back your no, or says that you have seen it for yourself
    python3 kit/tools/board.py same <<'EOF'   a line for each: <id> <id> …, which say that the same thing is wrong for the same reason; the first stands for all. What only shares a place, a topic or a remedy stays apart
    python3 kit/tools/board.py show <id> …    a finding, the lines joined in it and all that was said of it

What the others found opens to you when your own review is down: your lines here and your view in views/<your name>.md; at once if
you come after them. From then on each use also tells you what was said on your findings.
"""
import contextlib, fcntl, io, json, os, re, sys, time
from pathlib import Path

import assemble, stands
from readers import me, table

SEEN = Path(".board.json")
ALIKE = 0.3
SHOWN = 24_000
TAG = re.compile(r"^\W*?\[([a-z -]+?)(?:[ ,/]+(critical|high|medium|low))?(?:[ ,/]+(question|suggestion|error))?\]\s*", re.I)
LINE = re.compile(r"^\W*([a-z]+(?:-[a-z]+)*-\d{1,3}(?:-\d{1,4})?)\s*(?:[—–:-]+\s*)?(\S.*)$")


def keep(**event):
    with Path("board.jsonl").open("a", encoding="utf-8") as end:
        end.write(json.dumps({**event, "at": round(time.time())}, ensure_ascii=False) + "\n")


def given():
    return "" if sys.stdin.isatty() else sys.stdin.read()


def alike(items):
    """For each finding, the others that seem to say the same, nearest first."""
    words, weight = assemble.weighed({name: " ".join(str(item.get(key, "")) for key in ("title", "summary", "quote", "fix")) for name, item in items.items()})
    size = {name: sum(weight[word] ** 2 for word in held) ** 0.5 or 1 for name, held in words.items()}
    near = lambda one, other: sum(weight[word] ** 2 for word in words[one] & words[other]) / size[one] / size[other]
    return {one: [name for score, name in sorted(((near(one, other), other) for other in items if other != one), reverse=True) if score >= ALIKE][:2] for one in items}


def add(who, items):
    number = max([int(name.rsplit("-", 1)[1]) for name in items if name.rsplit("-", 1)[0] == who] or [0])
    lines = [line for line in map(str.strip, given().split("\n")) if line]
    out = []
    for number, line in enumerate(lines, number + 1):
        tag = TAG.match(line)
        kind = tag[1].strip().lower().replace(" ", "-") if tag else None
        if kind not in assemble.CATEGORIES:
            out += [f"{who}-{number}: {kind} is not a kind of finding; the kinds are {', '.join(assemble.CATEGORIES)}"] if tag else []
            tag = kind = None
        keep(add=f"{who}-{number}", by=who, text=line[tag.end():] if tag else line, **({"kind": kind, "severity": (tag[2] or "medium").lower(), "sort": (tag[3] or "error").lower()} if tag else {}))
    return [f"{len(lines)} lines, {who}-{number - len(lines) + 1} to {who}-{number}.", *out] if lines else ["Nothing was given: a line for each problem, on standard input."]


def claim(who, items):
    out, held = [], stands.claims(assemble.events(), items)
    for line in filter(None, map(str.strip, given().split("\n"))):
        verdict = stands.CLAIM.match(line)
        if verdict and verdict[1].lower() in held:
            keep(claim=verdict[1].lower(), by=who, verdict=verdict[2].lower(), because=verdict[3][:600])
        elif verdict:
            out.append(f"There is no claim {verdict[1]}.")
        elif len(held) >= stands.MOST_CLAIMS:
            out.append(f"There are {len(held)} claims already, as many as the report takes: {line[:60]}")
        else:
            said, _, where = line.rpartition(" — ")
            name = f"c{len(held) + 1}"
            held[name] = None
            keep(claim=name, by=who, text=(said or where)[:300], where=(where if said else "the paper")[:200])
            out.append(f"{name}: {(said or where)[:80]}")
    return out


def looked(who):
    out = []
    for line in filter(None, map(str.strip, given().split("\n"))):
        kind, _, said = line.partition(" — ")
        kind = kind.strip("[]- ").lower().replace(" ", "-")
        if kind in assemble.CATEGORIES:
            keep(looked=kind, by=who, said=said[:600])
        else:
            out.append(f"{kind[:40]} is not a kind of finding; the kinds are {', '.join(assemble.CATEGORIES)}")
    return out


def say(who, verb, items):
    out = []
    for line in filter(None, map(str.strip, given().split("\n"))):
        head = LINE.match(line)
        if not head:
            out.append(f"Not understood, a line begins with an id: {line[:80]}")
        elif head[1] not in items:
            out.append(f"{head[1]} is not on the board.")
        else:
            keep(on=items[head[1]]["in"] or head[1], by=who, holds={"yes": True, "no": False}.get(verb), said=head[2])
    return out


def line(name, item):
    also = f" (found by {len(item['finders'])})" if len(item["finders"]) > 1 else ""
    kind = f"[{item['kind']} {item['severity']}] " if item["kind"] else ""
    return f"   {name}{also} · {kind}{item['text']}"


def main(words):
    who, verb = me(), words[0] if words else ""
    if verb in ("--help", "-h"):
        return print(__doc__.strip())
    if verb not in ("", "add", "claim", "looked", "on", "no", "yes", "same", "show") or verb == "show" and len(words) < 2:
        sys.exit(__doc__)
    written = {path.stem: item for path, item in assemble.held("findings")}
    if verb == "show":
        items = assemble.board()
        for name in words[1:]:
            item = items.get(name)
            print("\n".join([name, item["text"] if item else "not on the board", *(f"{other}: {each['text']}" for other, each in items.items() if each["in"] == name),
                             *([json.dumps(written[name], ensure_ascii=False, indent=1)] if name in written else []), *(f"{each['by']}: {each['said']}" for each in (item or {"said": []})["said"])]) + "\n")
        return
    with open(".board.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        items, out = assemble.board(), []
        if verb == "add":
            out = add(who, items)
        elif verb == "claim":
            out = claim(who, items)
        elif verb == "looked":
            out = looked(who)
        elif verb == "same":
            for group in [words[1:]] if len(words) > 1 else [re.split(r"[\s,=]+", each.strip()) for each in given().split("\n") if each.strip()]:
                missing = [name for name in group if name not in items]
                if missing or len(group) < 2:
                    out.append(f"Not joined, {'not on the board' if missing else 'one id alone'}: {' '.join(missing or group)}")
                else:
                    keep(same=group, by=who)
        elif verb:
            out = say(who, verb, items)
        told = io.StringIO()
        with contextlib.redirect_stdout(told):
            assemble.main()
        known = json.loads(SEEN.read_text()) if SEEN.exists() else {}
        now = assemble.board()
        own = sum(item["by"] == who for item in now.values())
        # Whoever comes after the others has nothing of its own to keep apart: one after another, or when all that stands is written out.
        relay = os.environ.get("SHAREDNET_FIRST_TURN") == "relay"
        late = relay or bool(now) and not own and all(name in written or assemble.whole(item) and Path("views").exists() for name, item in now.items() if not item["in"] and not item["withdrawn"])
        if not Path("views", f"{who}.md").exists() and who not in known and not late:
            return print("\n".join([*out, "", f"{own} are yours. The others' open to you when your view is in views/{who}.md."]).strip())
        if who not in known:
            keep(opens=who)
        read, heard = known.get(who, [0, 0])
        events, items = assemble.events(), assemble.board()
        until = read
        if not verb:
            # A long print is cut in the middle by the terminal: as many lines as it shows whole, the rest with the next command.
            size, until = 0, len(events)
            for number, event in enumerate(events[read:], read):
                size += len(event["text"]) + 40 if "add" in event and event["by"] != who else 0
                if size > SHOWN:
                    until = number
                    break
        known[who] = [until, len(events)]
        SEEN.write_text(json.dumps(known))
    stand = {name: item for name, item in items.items() if not item["in"] and not item["withdrawn"]}
    mine = {name for name, item in items.items() if who in item["finders"]}
    said = [f"   {event['by']} on {event['on']}{' (does not hold)' if event['holds'] is False else ''}: {event['said']}" for event in events[heard:] if "on" in event and event["by"] != who and (event["on"] in mine or any(each["by"] == who for each in items[event["on"]]["said"]))]
    if said:
        out += ["", "Said on what you found or spoke of:", *said]
    fresh = [event["add"] for event in events[read:] if event.get("add") in stand and event["by"] != who]
    if verb:
        return print("\n".join([*out, "", f"{len(stand)} stand, {len(fresh)} of them by others and not read by you."]).strip())
    near = alike({name: {"summary": item["text"]} for name, item in stand.items()})
    if fresh:
        now = [event["add"] for event in events[read:until] if event.get("add") in fresh]
        out += ["", "Found by the others since you last looked:", *[line(name, items[name]) + (f"  [like {', '.join(sorted(near[name]))}?]" if near[name] else "") for name in now]]
        if until < len(events):
            return print("\n".join([*out, "", f"{len(fresh) - len(now)} more with the same command again."]).strip())
    report = stands.as_it_stands(events, items, sorted(path.stem for path in Path("views").glob("*.md")), len(list(Path("objections").glob("*.json"))), venue())
    if relay:
        # Who still looks for what the others missed is told what they found and what nobody has looked at, and nothing of what is left to do with it.
        return print("\n".join([*out, "", *report]).strip())
    pairs = {frozenset((name, other)) for name in stand for other in near[name]}
    if pairs:
        out += ["", "Alike in their words, perhaps the same:", "   " + "; ".join(sorted(" ~ ".join(sorted(pair)) for pair in pairs))]
    owed = [name for name in stand if name not in written and not assemble.whole(stand[name])]
    reading = sorted({event["by"] for event in events if "add" in event and event["by"] not in known and not Path("views", f"{event['by']}.md").exists()})
    out += ["", f"Still at a review of their own: {', '.join(reading)}"] if reading else []
    out += ["", f"Without a kind, how grave it is, or a Fix: {', '.join(owed)}"] if owed and not reading else []
    wrong = [re.sub(r"^WRONG  (findings/)?", "   ", each) for each in told.getvalue().split("\n") if each.startswith("WRONG")]
    out += ["", "To be put right:", *wrong] if wrong and not reading else []
    print("\n".join([*out, "", *report]).strip())


def venue():
    try:
        return bool(json.loads(Path("checks/paper.json").read_text()).get("venue"))
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    main(sys.argv[1:])
