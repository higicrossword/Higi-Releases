"""Synthetic offline geometry regressions; no publisher content or AI."""
import unittest
from PIL import Image, ImageDraw
import analyze


class HaaretzCrops(unittest.TestCase):
    def test_gutters_include_left_continuation(self):
        im = Image.new("L", (1500, 900), 255)
        draw = ImageDraw.Draw(im)
        # Previous grid, right clue column and continuation; the nominal
        # l//2 boundary cuts the left continuation.
        draw.rectangle((110, 150, 465, 600), fill=0)
        draw.rectangle((500, 120, 875, 870), fill=0)
        draw.rectangle((90, 640, 465, 870), fill=0)
        grid = {"bounds": [900, 150, 1450, 870]}
        right, left = analyze.haaretz_yoram_zones(im, grid)
        self.assertTrue(465 < right[0] < 500)
        self.assertEqual(left[2], right[0])
        self.assertTrue(600 < left[1] < 640)
        # No reliable gutter: recovery must not estimate a boundary.
        draw.rectangle((400, 100, 530, 870), fill=0)
        self.assertIsNone(analyze.haaretz_yoram_zones(im, grid))

    def test_initial_compound_number_only_with_direction(self):
        keys = ["V1", "V2", "V5", "V15"]
        line = [
            ("אנכי:", [180, 1, 200, 12]),
            ("5+1", [150, 1, 175, 12]),
            ("אנכי.", [100, 1, 145, 12]),
            ("בדיקה", [50, 1, 95, 12]),
            ("(6)", [20, 1, 45, 12]),
        ]
        second = [("2.", [170, 20, 190, 30]), ("בדיקה", [100, 20, 160, 30])]
        third = [("5.", [170, 40, 190, 50]), ("בדיקה", [100, 40, 160, 50])]
        fourth = [("15.", [170, 60, 190, 70]), ("בדיקה", [100, 60, 160, 70])]
        lines = [line, second, third, fourth]
        normalized = analyze.haaretz_combined_heading(keys, lines)
        self.assertEqual(normalized[0][1], ("1.", line[1][1]))
        self.assertEqual(lines[0][1][0], "5+1")
        self.assertEqual(set(analyze.candidates(keys, normalized)), set(keys))
        self.assertEqual(analyze.candidates(keys, normalized)["V1"][0][2], 175)
        for marker in ("5+9", "5+5", "1+99", "1"):
            bad = [[line[0], (marker, line[1][1]), *line[2:]], *lines[1:]]
            self.assertEqual(analyze.haaretz_combined_heading(keys, bad), bad)
        bad = [[("טקסט", line[0][1]), *line[1:]], *lines[1:]]
        self.assertEqual(analyze.haaretz_combined_heading(keys, bad), bad)


if __name__ == "__main__":
    unittest.main()
