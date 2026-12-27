"""The report as it stands: what the authors would get now, and what nobody knows yet. board.py ends with it.

What a report of this kind consists of is said in PARTS and nowhere else; the rest is the same for any work that several do together:
claims with what each of them says of it, findings by kind with who has looked there, and what only one of them has seen.
"""
import collections, re

VERDICTS = ("holds", "partly", "fails")
MOST_CLAIMS = 12
# A part of the fourth section: its name, what it is about, and the kinds of findings that belong to it.
PARTS = [("theory", "definitions, derivations, proofs", ("theory",)),
         ("design", "what was done, and whether it carries what is concluded", ("design", "rerun", "code")),
         ("numbers", "the paper's numbers against each other", ("numbers",)),
         ("figure", "figures, tables, layout", ("figure", "layout")),
         ("writing", "how it reads", ("writing",)),
         ("ai-writing", "text a reader will take for a model's", ("ai-writing",)),
         ("defensive", "hedges and excuses that hide what the paper shows", ("defensive",)),
         ("reference", "cited works, credit, what is new", ("reference", "citation", "novelty")),
         ("impact", "what it has to show and does not lead with", ("impact",)),
         ("submission", "what the venue asks", ("submission", "integrity"))]
ID = re.compile(r"\b[a-z]+(?:-[a-z]+)*-\d{1,3}-\d{1,4}\b")
CLAIM = re.compile(r"^\W*(c\d{1,2})\W+(holds|partly|fails)\b\s*(?:[—–:-]+\s*)?(.*)$", re.I)


def claims(events, items):
    """The paper's claims as the reviewers put them down, and what each reviewer last said of each."""
    held = {}
    for event in events:
        if "claim" in event and "text" in event:
            held[event["claim"]] = {"claim": event["text"], "where": event["where"], "by": event["by"], "said": {}}
        elif "claim" in event and event["claim"] in held:
            held[event["claim"]]["said"][event["by"]] = event
    for item in held.values():
        said = list(item["said"].values())
        item["verdict"] = (said[0]["verdict"] if len({each["verdict"] for each in said}) == 1 else "partly") if said else None
        worst = max(said, key=lambda each: VERDICTS.index(each["verdict"]), default=None)
        item["because"] = worst["because"] if worst else ""
        named = [name for each in said for name in ID.findall(each["because"]) if name in items]
        item["findings"] = list(dict.fromkeys(items[name]["in"] or name for name in named))
    return held


def looked(events, stand):
    """By part: who has looked there, having found something or said what they looked at."""
    there = collections.defaultdict(list)
    part = {kind: name for name, _, kinds in PARTS for kind in kinds}
    for name, by in [(part.get(event["looked"]), event["by"]) for event in events if "looked" in event] + [(part.get(item["kind"]), who) for item in stand.values() for who in item["finders"]]:
        if name and by not in there[name]:
            there[name].append(by)
    return there


def as_it_stands(events, items, views, objections, venue=False):
    stand = {name: item for name, item in items.items() if not item["in"] and not item["withdrawn"]}
    out = ["The report as it stands:", "", f"1. What it comes to: {'views by ' + ', '.join(views) if views else 'nobody has said yet'}", "2. What the paper claims:"]
    held = claims(events, items)
    for name, item in held.items():
        by = ", ".join(f"{who}{'' if each['verdict'] == item['verdict'] else ' says ' + each['verdict']}" for who, each in item["said"].items())
        out.append(f"   {name} {item['verdict'] + ' (' + by + ')' if by else 'nobody has looked'} · {item['claim'][:140]}")
    out += [] if held else ["   not put down yet"]
    grave = sorted((name for name, item in stand.items() if item["severity"] in ("critical", "high")), key=lambda name: (stand[name]["severity"] != "critical", -len(stand[name]["seen"]) + 2 * len(stand[name]["against"])))
    out += ["3. To be fixed first: " + ("; ".join(f"{name} {title(stand[name]['text'])}" for name in grave[:5]) + (f"; and {len(grave) - 5} more that are critical or high" if len(grave) > 5 else "") if grave else "nothing yet"), "4. The problems, by kind:"]
    there, count = looked(events, stand), collections.Counter(item["kind"] for item in stand.values())
    for name, about, kinds in PARTS:
        if name == "submission" and not venue and not any(count[kind] for kind in kinds):
            continue
        out.append(f"   {name} ({about}): {sum(count[kind] for kind in kinds)}, {'looked at by ' + ', '.join(there[name]) if there[name] else 'nobody has looked'}")
    if none := sum(item["kind"] is None for item in stand.values()):
        out.append(f"   of no kind yet: {none}")
    alone = [name for name in stand if not stand[name]["seen"] and not stand[name]["against"]]
    disputed = [name for name in stand if stand[name]["against"]]
    out.append(f"   {len(stand)} stand, {len(stand) - len(alone)} of them seen by a second reviewer" + (f"; critical or high and seen by nobody but who found them: {', '.join(name for name in grave if name in alone)}" if set(grave) & set(alone) else ""))
    out += [f"   not agreed on: {', '.join(disputed)}"] if disputed else []
    return [*out, f"5. What a reviewer may hold against it: {objections or 'nothing yet'}"]


def title(said):
    rest = said.partition(" — ")[2].strip() or said
    first = re.split(r"(?<=[.;:])\s", rest)[0].rstrip(".;:")
    return first if len(first) <= 90 else first[:87].rsplit(" ", 1)[0] + "…"
