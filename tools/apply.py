#!/usr/bin/env python3
"""Make a review's changes in your own copy of the source.

    python3 tools/apply.py deliverables/ my-paper/               every change
    python3 tools/apply.py deliverables/ my-paper/ F-01 F-03     these findings' changes
    python3 tools/apply.py deliverables/ my-paper/ small         the small corrections

A file that no longer reads as it did when it was reviewed is left as it is, and named.
"""
import json, sys
from pathlib import Path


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
        mine = sorted((edit for edit in edits if edit["file"] == name), key=lambda edit: (edit["line"], len(edit["old"])), reverse=True)
        if any(lines[edit["line"] - 1:edit["line"] - 1 + len(edit["old"])] != edit["old"] for edit in mine):
            print(f"changed since the review, left as it is: {path}")
            left += 1
            continue
        for edit in mine:
            lines[edit["line"] - 1:edit["line"] - 1 + len(edit["old"])] = edit["new"]
        path.write_bytes(ending.join(lines).encode("utf-8"))
        print(f"{len(mine)} {'change' if len(mine) == 1 else 'changes'}: {path}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
