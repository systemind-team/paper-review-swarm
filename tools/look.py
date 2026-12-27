"""A page, or a part of one, larger than its picture in pages/: what is too small to read there can be read here.

    python3 kit/tools/look.py 6                    the whole page
    python3 kit/tools/look.py 6 120 300 480 560    that part of it: left, top, right, bottom, in the pixels of pages/p-06.png
    python3 kit/tools/look.py supplementary/a.pdf 3 120 300 480 560
"""
import os, sys
from pathlib import Path

import prepare

SCALE, WIDEST = 1.6, 1600


def look(pdf, page, part=None):
    import pypdfium2
    sheet = pypdfium2.PdfDocument(str(pdf))[page - 1]
    wide, high = (side * SCALE for side in sheet.get_size())
    left, top, right, bottom = part or (0, 0, wide, high)
    left, top, right, bottom = max(0, min(left, right)), max(0, min(top, bottom)), min(wide, max(left, right)), min(high, max(top, bottom))
    if right - left < 4 or bottom - top < 4:
        raise SystemExit(f"nothing there: the page's picture is {wide:.0f} by {high:.0f}")
    scale = min(8 * SCALE, SCALE * WIDEST / max(right - left, bottom - top))
    # PDFium leaves off so much on each side: left, bottom, right, top.
    picture = sheet.render(scale=scale, crop=tuple(max(0, side) / SCALE for side in (left, high - bottom, wide - right, top))).to_pil()
    into = prepare.CHECKS / "look"
    into.mkdir(parents=True, exist_ok=True)
    path = into / f"{'' if pdf == prepare.PDF else pdf.stem + '-'}p-{page:02d}{'' if part is None else '-' + '-'.join(f'{side:.0f}' for side in (left, top, right, bottom))}.png"
    picture.save(path)
    return path, picture.size


def main(words):
    pdf = prepare.PDF
    if words and words[0].lower().endswith(".pdf"):
        pdf, words = Path(words[0]).resolve(), words[1:]
    try:
        page, part = int(words[0]), [float(word) for word in words[1:]]
        assert page > 0 and len(part) in (0, 4)
    except (IndexError, ValueError, AssertionError):
        raise SystemExit(__doc__)
    path, size = look(pdf, page, part or None)
    print(f"{path.relative_to(prepare.ROOT)}, {size[0]} by {size[1]}: open it.")


if __name__ == "__main__":
    python = prepare.TOOLS / "venv" / "bin" / "python"
    try:
        import pypdfium2
    except ImportError:
        if not python.exists():
            raise SystemExit("The PDF cannot be drawn here: use the picture in pages/.")
        os.execv(python, [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])
    main(sys.argv[1:])
