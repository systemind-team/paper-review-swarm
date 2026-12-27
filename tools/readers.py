"""Who is here and who has read what, kept by the tools as they are used."""
import fcntl, os, re
from pathlib import Path

AREAS = Path("areas.md")


def me():
    """The agent that runs this: each has a home of its own, named after it."""
    name = os.environ.get("SEAT") or Path.home().name
    return name if re.fullmatch(r"[a-z]+(?:-[a-z]+)*-\d{1,3}", name) else "somebody"


def table():
    """areas.md by the number of its row: [area, where, readers, notes]."""
    lines = AREAS.read_text(encoding="utf-8").split("\n") if AREAS.exists() else []
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines if line.startswith("|")][2:]
    return {number: (row + [""] * 4)[:4] for number, row in enumerate(rows, 1)}


def keep(change):
    with open(".areas.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines = AREAS.read_text(encoding="utf-8").split("\n")
        at = [index for index, line in enumerate(lines) if line.startswith("|")][2:]
        for index, (number, row) in zip(at, table().items()):
            if change(number, row):
                lines[index] = "| " + " | ".join(row) + " |"
        beside = AREAS.with_name(".areas.md.new")
        beside.write_text("\n".join(lines), encoding="utf-8")
        os.replace(beside, AREAS)


def reader(row, seat):
    names = [name for name in row[2].split(", ") if name]
    row[2] = ", ".join(names if seat in names else [*names, seat])


def saw_text(seat, part):
    """A part of the paper was printed for this agent: the areas whose first line it holds have a reader."""
    if not AREAS.exists():
        return
    held, name = {}, None
    for line in part.split("\n"):
        if line.startswith("== "):
            name = line[3:].strip()
            held.setdefault(name, set())
        elif name and (number := re.match(r"(\d+)\t", line)):
            held[name].add(int(number[1]))

    def change(_, row):
        if pages := re.fullmatch(r"pages/p-(\d+)", row[1]):
            there = f"{row[1]}.txt" in held
        elif place := re.fullmatch(r"(paper/[^\s:;,]+):(\d+)-(\d+)", row[1]):
            there = any(int(place[2]) <= number <= int(place[3]) for number in held.get(place[1], ()))
        else:
            there = False
        if there:
            reader(row, seat)
        return there
    keep(change)
