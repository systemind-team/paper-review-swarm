#!/usr/bin/env python3
"""The whole paper in order, in parts small enough that no agent's terminal cuts one in the middle.

    python3 kit/tools/read.py            the first part, and how many there are
    python3 kit/tools/read.py 2 3        the parts asked for (one command each keeps them whole)

The source where there is one, each file at the place it is included, with its line numbers; else the
text of the PDF's pages. A `cat` of every page is cut in the middle, and what was cut is not seen.
"""
import re, sys
from pathlib import Path

from prepare import PAPER, ROOT, CHECKS, read, tex_tree
from readers import me, saw_text

# Terminals keep about 10,000 tokens, or 30,000 characters, of what a command prints.
PART = 26_000
AFTER = """That was the whole paper. What you could write now is a first impression, the one everybody has: a careful reader of ten pages is left with thirty or forty problems and one of sixty pages, appendices and all, with well over a hundred; ten means that only what was striking was seen. Where the text came from a PDF, its formulas are garbled here and its figures are not here at all: they are in the pages' pictures (pages/p-NN.png; kit/tools/look.py shows a part of one larger). What the paper says of the works it cites stands beside their own abstracts in checks/cited-*.md, a minute or two after the start. What the others have found by now, and how to say what you have: python3 kit/tools/board.py --help"""


def source():
    """The paper's own text in reading order, a line of it to a line, or nothing where only a PDF was given."""
    import json
    held = CHECKS / "paper.json"
    main = json.loads(read(held)).get("main") if held.exists() else None
    if not main or not (ROOT / main).exists():
        return []
    rows = []
    for path in tex_tree(ROOT / main):
        name = path.relative_to(ROOT).as_posix()
        rows.append(f"== {name}")
        # A comment is not in the paper; its line keeps its number.
        rows += [f"{number}\t{line}" for number, line in enumerate(read(path).split("\n"), 1) if line.strip() and not line.lstrip().startswith("%")]
    return rows


def pages():
    rows = []
    for path in sorted((ROOT / "pages").glob("p-*.txt")):
        rows += [f"== pages/{path.name}", *read(path).split("\n")]
    return rows


def parts(rows):
    made, size = [[]], 0
    for row in rows:
        # One line may be a whole section: it is cut where a sentence ends rather than lost.
        for piece in re.findall(rf"(?s).{{1,{PART // 2}}}(?:(?<=[.;}}])\s|$)|.{{1,{PART // 2}}}", row) or [row]:
            if size + len(piece.encode()) > PART and made[-1]:
                made.append([])
                size = 0
            made[-1].append(piece)
            size += len(piece.encode()) + 1
    return ["\n".join(part) for part in made]


def main():
    made = parts(source() or pages())
    if not any(made):
        sys.exit("The paper is not here yet: run kit/tools/prepare.py first.")
    for number in [int(each) for each in sys.argv[1:] if each.isdigit()] or [1]:
        if not 1 <= number <= len(made):
            sys.exit(f"The paper has parts 1 to {len(made)}.")
        print(made[number - 1])
        saw_text(me(), made[number - 1])
        print(f"\n[part {number} of {len(made)}]" + (f" Next: python3 kit/tools/read.py {number + 1}" if number < len(made) else f"\n\n{AFTER}"))


if __name__ == "__main__":
    main()
