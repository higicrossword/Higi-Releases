import unittest
from unittest.mock import patch

from PIL import Image

import analyze as a
import audit


class Offline(unittest.TestCase):
    def test_rtl(self):
        self.assertEqual(
            a.keys(["..#..", "..#.."]),
            {"H": ["H1", "H3", "H5", "H6"], "V": ["V1", "V2", "V3", "V4"]},
        )

    def test_ordered_missing_tens(self):
        words = [(0, x, None) for x in ["1.", "5.", "1.", "3."]]
        self.assertEqual(
            a.align(["V1", "V5", "V11", "V13"], words), {i: i for i in range(4)}
        )

    def test_ambiguous_anchor(self):
        self.assertEqual(a.align(["V1"], [(0, "1.", None), (1, "1.", None)]), {})

    def test_missing_boundary(self):
        lines = [
            [(str(i) + ".", [60, y, 80, y + 5]), ("מילה", [5, y, 55, y + 5])]
            for y, i in enumerate([1, 3, 4], 1)
        ]
        self.assertEqual(
            set(a.candidates(["H1", "H2", "H3", "H4"], lines)), {"H3", "H4"}
        )

    def test_exclusive(self):
        a1 = [[1, 2, 10, 6]]
        a2 = [[9, 2, 11, 6]]
        self.assertEqual(a.exclusive({"H1": a1, "V1": a2}, {}), {})
        self.assertEqual(a.exclusive({"H1": a1}, {"V1": a2}), {"V1": a2})
        manual = {"H1": a1, "V1": a2}
        self.assertEqual(a.exclusive({}, manual), manual)

    def test_frozen_and_manual(self):
        with patch.object(a, "bridge", return_value=["V1 1 1 6 6", "H1 1 1 6 6"]):
            locked = {"H1": [[2, 2, 7, 7]]}
            self.assertEqual(
                a.plan(
                    None,
                    None,
                    "YEDIOTH_MONDAY_DEKEL",
                    {"rows": ["..", ".."]},
                    {},
                    locked,
                    Image.new("L", (9, 9)),
                ),
                locked,
            )

    def test_structure(self):
        data = (
            "<tr>"
            + 7 * '<td><img src="b.gif"></td>'
            + "</tr><td>אנכי:<br>1. בדיקה</td><td>אופקי:<br>2. בדיקה</td>"
        )
        self.assertEqual(
            audit.structured("html", data.encode("cp1255")),
            (["#######"], {"V": ["V1"], "H": ["H2"]}),
        )

    def test_band(self):
        lines = a.normalize(
            [[("א", (5, 2, 10, 12))], [("ב", (5, 10, 11, 22))]], (0, 0, 100, 100)
        )
        self.assertLessEqual(lines[0][0][1][3], lines[1][0][1][1])

    def test_systematic_ocr_requires_complete_sequence(self):
        ids = ["V" + str(i) for i in (1, 2, 3, 4, 5, 6, 7, 11, 13, 16, 17, 19, 20, 23)]
        words = [(0, k[1:].replace("3", "5") + ".", None) for k in ids]
        self.assertEqual(len(a.consistent_digits(ids, words)), len(ids))
        self.assertFalse(a.consistent_digits(ids, words[:-1]))
        words[2] = (0, "6.", None)
        self.assertFalse(a.consistent_digits(ids, words))
