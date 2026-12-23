#!/usr/bin/env python3
"""Make a review's changes in your own copy of the source.

    python3 tools/apply.py deliverables/ my-paper/               every change
    python3 tools/apply.py deliverables/ my-paper/ F-01 F-03     these findings' changes
    python3 tools/apply.py deliverables/ my-paper/ small         the small corrections

A file that no longer reads as it did when it was reviewed is left as it is, and named.
"""
import json, sys
from pathlib import Path


def span(edit):
    """What an edit really changes, in characters from the start of its first line (`spanOf` in src/edits.ts)."""
    old, new = ("".join(line + "\n" for line in edit[side]) for side in ("old", "new"))
    same = lambda one, two: next((index for index, (a, b) in enumerate(zip(one, two)) if a != b), min(len(one), len(two)))
    head = same(old, new)
    tail = min(same(old[::-1], new[::-1]), min(len(old), len(new)) - head)
    return head, len(old) - tail, new[head:len(new) - tail]


def clash(one, two):
    """Two edits that cannot both be made: they change a character in common, or insert at one place."""
    if one["file"] != two["file"]:
        return False
    if one["line"] > two["line"]:
        one, two = two, one
    apart = two["line"] - one["line"]
    if apart > len(one["old"]):
        return False
    start = sum(len(line) + 1 for line in one["old"][:apart])
    (a, b, _), (c, d, _) = span(one), span(two)
    return a == c + start if a == b and c == d else a < d + start and c + start < b


def made(lines, edits):
    """A file's lines with the edits made, none of which clash."""
    text, changes = "".join(line + "\n" for line in lines), []
    for edit in edits:
        start = sum(len(line) + 1 for line in lines[:edit["line"] - 1])
        head, end, new = span(edit)
        changes.append((start + head, start + end, new))
    for head, end, new in sorted(changes, reverse=True):
        text = text[:head] + new + text[end:]
    return text[:-1].split("\n") if text else []


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    review, paper, chosen = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), sys.argv[3:]
    held = json.loads((review / "findings.json").read_text(encoding="utf-8"))
    offered = {item["id"]: item.get("edits", []) for item in held["findings"] if item.get("edits")}
    if held.get("corrections"):
        offered["small"] = held["corrections"]
    unknown = [name for name in chosen if name not in offered]
    if unknown:
        raise SystemExit(f"No change for {', '.join(unknown)}. There is one for: {', '.join(offered) or 'nothing'}.")
    edits = [edit for name in (chosen or offered) for edit in offered[name]]
    left = 0
    for name in sorted({edit["file"] for edit in edits}):
        path = (paper / name[len("paper/"):]).resolve()
        if paper not in path.parents or not path.is_file():
            print(f"not there: {path}")
            left += 1
            continue
        raw = path.read_bytes().decode("utf-8")
        ending = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.replace("\r\n", "\n").split("\n")
        mine = [edit for edit in edits if edit["file"] == name]
        if any(lines[edit["line"] - 1:edit["line"] - 1 + len(edit["old"])] != edit["old"] for edit in mine):
            print(f"changed since the review, left as it is: {path}")
            left += 1
            continue
        path.write_bytes(ending.join(made(lines, mine)).encode("utf-8"))
        print(f"{len(mine)} {'change' if len(mine) == 1 else 'changes'}: {path}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
