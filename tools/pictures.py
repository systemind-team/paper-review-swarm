"""Finds parts of the paper's photographs that are printed twice: the same field of cells, blot or scan under two labels.

    .tools/venv/bin/python kit/tools/pictures.py        writes checks/pictures.md and a picture of each pair beside it

Every textured patch of a picture is looked for in the whole of it, and in the other pictures, by normalised
cross-correlation, as it stands and mirrored or turned by 180 degrees. Only the fine texture is compared, and only a
patch that is like one other place and no third: bands, bars and edges are like each other everywhere. Patches that
agree on one shift make a pair.
A pair is a lead: an inset, a merged channel or one panel shown again on purpose is not an error.
"""
import concurrent.futures, pathlib, sys, time
import numpy as np
from PIL import Image, ImageDraw

# A panel of a printed figure may be 80 pixels wide, so a patch is a third of that.
SIDE, PATCH, LIKE, ALONE, VOTES, SECONDS = 1200, 28, 0.85, 0.25, 4, 330
TURNS = {"as it stands": lambda a: a, "mirrored left to right": lambda a: a[:, ::-1], "mirrored top to bottom": lambda a: a[::-1], "turned by 180 degrees": lambda a: a[::-1, ::-1]}


def pictures(pdf):
    """(page, number on the page, the picture) of every large picture in the PDF."""
    import pypdfium2, pypdfium2.raw as raw
    document, seen = pypdfium2.PdfDocument(str(pdf)), set()
    for page in range(min(len(document), 150)):
        number = 0
        for item in document[page].get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
            try:
                width, height = item.get_px_size() if hasattr(item, "get_px_size") else item.get_size()
                if min(width, height) < 120:
                    continue
                number += 1
                image = item.get_bitmap(render=False).to_pil().convert("RGB")
            except Exception:
                continue
            key = (image.size, image.resize((16, 16)).tobytes())
            if key not in seen:
                seen.add(key)
                yield page + 1, number, image


def quick(least):
    """The least size from there up that a Fourier transform is quick for: 2, 3 and 5 are its only factors."""
    def smooth(size):
        for factor in (2, 3, 5):
            while size % factor == 0:
                size //= factor
        return size == 1
    return next(size for size in range(least, 2 * least + 1) if smooth(size))


class Sheet:
    """One picture, small and grey, with what normalised cross-correlation needs worked out once."""

    def __init__(self, page, number, image):
        self.page, self.number, self.image = page, number, image
        self.scale = max(1.0, max(image.size) / SIDE)
        small = image.convert("L").resize((max(PATCH, round(image.width / self.scale)), max(PATCH, round(image.height / self.scale))), Image.Resampling.BOX)
        printed = np.asarray(small, dtype=np.float32)
        height, width = printed.shape
        total = lambda a: np.pad(a.astype(np.float64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        around = total(np.pad(printed, 4, mode="edge"))
        self.grey = (printed - ((around[9:, 9:] - around[:-9, 9:] - around[9:, :-9] + around[:-9, :-9]) / 81)).astype(np.float32)
        self.shape = (quick(height + PATCH), quick(width + PATCH))
        self.wave = np.fft.rfft2(self.grey, self.shape)
        window = lambda s: s[PATCH:, PATCH:] - s[:-PATCH, PATCH:] - s[PATCH:, :-PATCH] + s[:-PATCH, :-PATCH]
        self.sum, square = window(total(self.grey)), window(total(self.grey ** 2))
        self.spread = np.sqrt(np.maximum(square - self.sum ** 2 / PATCH ** 2, 1e-3))
        plain = window(total((printed > 243) | (printed < 6))) / PATCH ** 2
        # A photograph's patch has some contrast, little of it bare paper or bare black, as a graph's or a label's is,
        # and grain all over: a drawing is flat between its lines, and its borders and icons are like each other.
        grain = window(total(np.abs(self.grey) > 1.5)) / PATCH ** 2
        self.good = (self.spread > 3 * PATCH) & (plain < 0.35) & (grain > 0.6)

    def patches(self, step):
        return [(y, x) for y in range(0, self.good.shape[0], step) for x in range(0, self.good.shape[1], step) if self.good[y, x]]

    def like(self, patch):
        """How like the patch every place of this picture is, from -1 to 1."""
        patch = patch - patch.mean()
        size = float(np.sqrt((patch ** 2).sum()))
        found = np.fft.irfft2(self.wave * np.conj(np.fft.rfft2(patch, self.shape)), self.shape)[:self.spread.shape[0], :self.spread.shape[1]]
        return np.where(self.good, found / (self.spread * max(size, 1e-3)), 0)


def compare(one, other, step, until, turns):
    """Pairs of places in two pictures, or in one, that hold the same: [(votes, how, box in one, box in other)]."""
    out = []
    for how in turns:
        votes = {}
        for y, x in one.patches(step):
            if time.time() > until:
                return out, False
            score = other.like(TURNS[how](one.grey[y:y + PATCH, x:x + PATCH]))
            if one is other:
                # A place is like itself and its near neighbours.
                score[max(0, y - PATCH // 2):y + PATCH // 2, max(0, x - PATCH // 2):x + PATCH // 2] = 0
            to_y, to_x = np.unravel_index(int(score.argmax()), score.shape)
            best = score[to_y, to_x]
            score[max(0, to_y - PATCH // 2):to_y + PATCH // 2, max(0, to_x - PATCH // 2):to_x + PATCH // 2] = 0
            # In one picture a turned pair has the same shift from both its ends: one end is enough.
            if best >= LIKE and score.max() < best - ALONE and not (one is other and how != "as it stands" and (to_x, to_y) < (x, y)):
                shift = (to_y - y, to_x - x) if how == "as it stands" else (to_y + y if "top" in how or "180" in how else to_y - y, to_x + x if "left" in how or "180" in how else to_x - x)
                votes.setdefault((round(shift[0] / 6), round(shift[1] / 6)), []).append((y, x, int(to_y), int(to_x)))
        used = set()
        for key in sorted(votes, key=lambda each: -len(votes[each])):
            near = [place for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (key[0] + dy, key[1] + dx) not in used for place in votes.get((key[0] + dy, key[1] + dx), [])]
            used |= {(key[0] + dy, key[1] + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)}
            if len(near) >= VOTES and len({y for y, *_ in near}) > 1 and len({x for _, x, *_ in near}) > 1:
                box = lambda ys, xs: (min(xs), min(ys), max(xs) + PATCH, max(ys) + PATCH)
                here, there = box([p[0] for p in near], [p[1] for p in near]), box([p[2] for p in near], [p[3] for p in near])
                # A band or a cell that is its own mirror image is in one place, not in two.
                shared = max(0, min(here[2], there[2]) - max(here[0], there[0])) * max(0, min(here[3], there[3]) - max(here[1], there[1]))
                if one is other and shared > 0.3 * (here[2] - here[0]) * (here[3] - here[1]):
                    continue
                # The same pair is found from both its ends.
                if not (one is other and any(close(here, b) and close(there, a) for _, _, a, b in out)):
                    out.append((len(near), how, here, there))
    return out, True


def close(box, other):
    return abs(box[0] - other[0]) + abs(box[1] - other[1]) < PATCH


def show(one, other, here, there, path):
    """The two places side by side, each in a frame, with the picture around it."""
    def framed(sheet, box):
        image = sheet.image.copy()
        ImageDraw.Draw(image).rectangle([edge * sheet.scale for edge in box], outline=(255, 0, 0), width=max(3, round(3 * sheet.scale)))
        image.thumbnail((900, 900))
        return image
    left, right = framed(one, here), framed(other, there)
    both = Image.new("RGB", (left.width + right.width + 20, max(left.height, right.height)), "white")
    both.paste(left, (0, 0))
    both.paste(right, (left.width + 20, 0))
    both.save(path)


def main(root):
    started, folder = time.time(), root / "checks"
    folder.mkdir(exist_ok=True)
    sheets = [Sheet(*each) for each in pictures(root / "paper.pdf")]
    photos = [sheet for sheet in sheets if sheet.good.mean() > 0.08]
    rows, whole = [], True
    # Where time may run out, what is found most often goes first: a picture against itself, against the others, and against itself turned.
    fine = {id(a): max(12, round((a.good.sum() / 800) ** 0.5)) for a in photos}
    first, *turned = TURNS
    jobs = [(a, a, fine[id(a)], started + SECONDS, [first]) for a in photos]
    jobs += [(a, b, max(24, round((a.good.sum() / 60) ** 0.5)), started + SECONDS, [first]) for index, a in enumerate(photos) for b in photos[index + 1:]]
    jobs += [(a, a, fine[id(a)], started + SECONDS, [turn]) for turn in turned for a in photos]
    with concurrent.futures.ThreadPoolExecutor() as pool:
        for (one, other, *_), (found, done) in zip(jobs, pool.map(lambda job: compare(*job), jobs)):
            # A cell that is nearly its own mirror image is found as it stands and turned.
            rows += [(votes, one, other, how, here, there) for votes, how, here, there in found
                     if not any(one is a and other is b and (close(here, c) and close(there, d) or one is other and close(here, d) and close(there, c)) for _, a, b, _, c, d in rows)]
            whole &= done
    rows.sort(key=lambda row: -row[0])
    share = lambda sheet, box: f"{box[0] * 100 // sheet.grey.shape[1]:.0f}–{min(100, box[2] * 100 // sheet.grey.shape[1]):.0f} % from the left, {box[1] * 100 // sheet.grey.shape[0]:.0f}–{min(100, box[3] * 100 // sheet.grey.shape[0]):.0f} % from the top"
    lines = [f"{len(sheets)} pictures in the PDF, {len(photos)} with photographs, scans or blots; {len(rows)} pairs of places in them hold the same picture{'' if whole else ' (stopped at its time limit: not every pair was compared)'}.", "",
             "Look at each pair's picture, then at the captions: the same field under two labels, two conditions or two experiments is an error; an inset, a merged channel, a shared control that the caption names, or a repeated logo is not.", ""]
    for number, (votes, one, other, how, here, there) in enumerate(rows[:30], 1):
        name = f"same-{number}.png"
        show(one, other, here, there, folder / name)
        lines.append(f"- page {one.page}, picture {one.number}: {share(one, here)}; the same {how} on page {other.page}, picture {other.number}: {share(other, there)} ({votes} patches agree). checks/{name}")
    (folder / "pictures.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(lines[0], f"{time.time() - started:.0f} s")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path.cwd())
