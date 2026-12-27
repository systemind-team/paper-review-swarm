"""python3 test/test_pictures.py: needs numpy and Pillow, and is passed over without them."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.dont_write_bytecode = True
try:
    import numpy as np
    from PIL import Image
    import pictures
except ImportError:
    np = None


@unittest.skipUnless(np, "needs numpy and Pillow")
class Twice(unittest.TestCase):
    """Four fields of cells in one figure: the same field under two labels is said, different fields are not."""

    def figure(self, *seeds, turn=lambda a: a):
        sheet = np.full((260, 60 + 230 * len(seeds)), 255, dtype=np.uint8)
        for place, seed in enumerate(seeds):
            noise = np.random.default_rng(seed).normal(0, 1, (212, 212))
            for _ in range(2):
                noise = (noise + np.roll(noise, 1, 0) + np.roll(noise, 1, 1) + np.roll(noise, -1, 0)) / 4
            field = np.clip(128 + noise / noise.std() * 35, 0, 255).astype(np.uint8)[6:206, 6:206]
            sheet[30:230, 30 + 230 * place:230 + 230 * place] = turn(field) if place == len(seeds) - 1 else field
        return pictures.Sheet(6, 1, Image.fromarray(sheet).convert("RGB"))

    def pairs(self, sheet):
        return pictures.compare(sheet, sheet, 16, float("inf"), list(pictures.TURNS))[0]

    def test_the_same_field_under_two_labels(self):
        (votes, how, here, there), = self.pairs(self.figure(1, 2, 1))
        self.assertEqual(how, "as it stands")
        self.assertGreater(votes, 20)
        self.assertEqual(abs(here[0] - there[0]), 460)

    def test_the_same_field_mirrored(self):
        (_, how, _, _), = self.pairs(self.figure(1, 2, 1, turn=lambda a: a[:, ::-1]))
        self.assertEqual(how, "mirrored left to right")

    def test_different_fields(self):
        self.assertEqual(self.pairs(self.figure(1, 2, 3, 4)), [])


class Larger(unittest.TestCase):
    """The part asked for is the part that is drawn."""

    def test_a_part_of_a_page(self):
        try:
            import pypdfium2, look
        except ImportError:
            self.skipTest("needs pypdfium2")
        with tempfile.TemporaryDirectory() as folder:
            held, look.prepare.CHECKS, look.prepare.PDF = (look.prepare.CHECKS, look.prepare.PDF), Path(folder) / "checks", Path(folder) / "paper.pdf"
            try:
                # A page of 200 by 300 points with a black square from 100, 60 to 120, 80: from 160, 96 to 192, 128 in its picture.
                sheet = np.full((300, 200), 255, dtype=np.uint8)
                sheet[60:80, 100:120] = 0
                Image.fromarray(sheet).convert("RGB").save(look.prepare.PDF, resolution=72)
                whole, _ = look.look(look.prepare.PDF, 1)
                part, size = look.look(look.prepare.PDF, 1, (150, 86, 202, 138))
                drawn = np.asarray(Image.open(part).convert("L")) < 128
                self.assertEqual(whole.name, "p-01.png")
                self.assertGreater(min(size), 400)
                rows, columns = np.where(drawn)
                for side, share in ((rows.min(), 10 / 52), (rows.max(), 42 / 52), (columns.min(), 10 / 52), (columns.max(), 42 / 52)):
                    self.assertAlmostEqual(side / size[0], share, delta=0.03)
            finally:
                look.prepare.CHECKS, look.prepare.PDF = held


if __name__ == "__main__":
    unittest.main()
