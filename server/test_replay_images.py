import base64
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import decode as d
import replay_images as images
from test_decode import EXPECTED, LENGTHS, mock

ENGINE = os.getenv("HIGI_QA_ENGINE")
CLAUDE, PRIMARY, SOL, LITE = d.MODELS


def png(width, height, color):
    stream = io.BytesIO()
    Image.new("RGB", (width, height), color).save(stream, format="PNG")
    return stream.getvalue()


SCANS = [png(300 + n, 600, n * 8) for n in range(6)]


def gem(h=True, v=True, selected=2, **fields):
    root = {
        "selected_image": selected,
        "horizontal": [
            {
                "number": 1,
                "text": "ראשון (מ)",
                "lengths_right_to_left": [4, 3],
                "printed_lengths": [3, 4],
            }
        ]
        if h
        else [],
        "vertical": [{"number": 1, "text": "שני", "lengths_right_to_left": [3]}]
        if v
        else [],
        **fields,
    }
    return {
        "candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(root)}]}}
        ]
    }


def run_chain(
    replies, engine=None, expected=EXPECTED, lengths=LENGTHS, group=None, series=""
):
    calls = []
    selected = {}

    def transport(model, req):
        calls.append((model, req))
        item = replies[len(calls) - 1]
        if isinstance(item, Exception):
            raise item
        return item

    text, history = d.chain(
        expected,
        SCANS if group is None else group,
        transport,
        lengths,
        series,
        engine=engine,
        selection=selected,
    )
    return text, history, calls, selected


class Replay(unittest.TestCase):
    def test_workers_cap_and_select(self):
        for model in (CLAUDE, SOL):
            req = d.request(model, EXPECTED, SCANS)
            self.assertEqual(len(req["images"]), 3)
            for i, url in enumerate(req["images"]):
                self.assertTrue(url.startswith("data:image/jpeg;base64,"))
                with Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))) as out:
                    self.assertEqual(out.size, (300 + i, 600))
        a = mock(CLAUDE) | {"selectedSource": 9}
        self.assertEqual(run_chain([a])[3]["index"], 2)
        self.assertEqual(run_chain([{}, gem(selected=-1)])[3]["index"], 0)
        self.assertEqual(run_chain([{}, gem(selected=7)])[3]["index"], 4)
        self.assertEqual(
            run_chain([{}, gem(selected=3)], group=SCANS[:1])[3]["index"], 0
        )

    def test_partial_atomic(self):
        for initial, extra in [
            (gem(v=False), gem(h=False)),
            (gem(False, False), gem()),
        ]:
            text, log, calls, selected = run_chain([{}, initial, extra])
            self.assertEqual([m for m, _ in calls], [CLAUDE, PRIMARY, PRIMARY])
            self.assertEqual(log[-1], [PRIMARY, "accepted"])
            self.assertEqual(selected["index"], 1)
            self.assertEqual(text, {"H1": "ראשון (מ) (3,4)", "V1": "שני (3)"})

    def test_no_overwrite_or_mixed_results(self):
        for extra in [
            gem(),
            gem(False, False),
            TimeoutError(),
            gem(False, True, vertical=[{"number": 1, "text": "שגוי (4)"}]),
            gem(False, True, vertical=[{"number": 9, "text": "חדש (3)"}]),
        ]:
            text, _, calls, selected = run_chain([{}, gem(v=False), extra, mock(SOL)])
            self.assertEqual([m for m, _ in calls], [CLAUDE, PRIMARY, PRIMARY, SOL])
            self.assertEqual(text["H1"], "מילה ראשונה (3,4)")
            self.assertEqual(selected, {"model": SOL, "index": 0})
            self.assertEqual(len(calls[-1][1]["images"]), 3)

    def test_no_unbounded_repair(self):
        for initial in [
            gem(False, False, printed_counts={"horizontal": 2, "vertical": 1}),
            TimeoutError(),
            {"error": "blocked"},
        ]:
            text, _, calls, selected = run_chain(
                [mock(CLAUDE) | {"down": []}, initial, {}, gem(False, True)]
            )
            self.assertEqual([m for m, _ in calls], list(d.MODELS))
            self.assertEqual((text, selected), ({}, {}))
        _, _, calls, _ = run_chain(
            [{}, gem(False, False), {}, {}],
            expected={"H": ["H1", "H2"], "V": ["V1"]},
            lengths=LENGTHS | {"H2": 4},
        )
        self.assertEqual([m for m, _ in calls], list(d.MODELS))

    def test_invalid_part_repaired_from_new_read(self):
        initial = gem(
            horizontal=[
                {
                    "number": 1,
                    "text": "פסול",
                    "printed_lengths": [4, 3],
                    "lengths_right_to_left": [4, 3],
                }
            ]
        )
        text, _, calls, _ = run_chain([{}, initial, gem(v=False)])
        self.assertEqual(text["H1"], "ראשון (מ) (3,4)")
        self.assertEqual([m for m, _ in calls], [CLAUDE, PRIMARY, PRIMARY])

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "page.png").write_bytes(SCANS[0])
            (path / "page-2.png").write_bytes(SCANS[1])
            result = {"issue": "test", "hash": "original"}
            manifest = result | {
                "pages": [hashlib.sha256(x).hexdigest() for x in SCANS[:2]]
            }
            (path / "sources.json").write_text(json.dumps(manifest))
            self.assertEqual(images.bundle(path, path, result), SCANS[:2])
            self.assertEqual(
                images.bundle(path, path, result | {"manual": ["V1"]}), SCANS[:1]
            )
            with self.assertRaises(ValueError):
                images.bundle(path, path, result | {"issue": "other"})
            (path / "page-2.png").write_bytes(SCANS[2])
            with self.assertRaises(ValueError):
                images.bundle(path, path, result)

    @unittest.skipUnless(ENGINE, "private QA helper")
    def test_actual_templates_and_crops(self):
        text, _, calls, _ = run_chain(
            [{}, gem(v=False, selected=5), gem(h=False)], ENGINE, series=d.MAARIV
        )
        self.assertEqual(text["V1"], "שני (3)")
        initial = calls[1][1]["contents"][0]["parts"]
        self.assertEqual(len(initial), 11)
        self.assertIn("selected_image", initial[-1]["text"])
        self.assertIn("מעריב, עודד רוזן.", initial[-1]["text"])
        parts = calls[2][1]["contents"][0]["parts"]
        self.assertIn("מאונך 1.", parts[-1]["text"])
        self.assertNotIn("מאוזן 1", parts[-1]["text"])
        self.assertIn("מעריב, עודד רוזן.", parts[-1]["text"])
        sources = [
            base64.b64decode(p["inline_data"]["data"])
            for p in parts
            if "inline_data" in p
        ]
        self.assertEqual(sources[0], SCANS[4])
        self.assertEqual(len(sources), 4)
        for raw, size in zip(
            sources[1:], [(170, 360), (171, 360), (171, 360)], strict=True
        ):
            with Image.open(io.BytesIO(raw)) as im:
                self.assertEqual(im.size, size)
        tiny = images.repair(png(150, 100, 0), EXPECTED, {"V1": "נשמר (3)"}, "", ENGINE)
        self.assertEqual(len(tiny), 3)

    def test_empty_or_failed_routes_do_not_retain_selection(self):
        choice = {"index": 3}
        text, _ = d.chain(
            EXPECTED, [], lambda *_: self.fail("empty input"), LENGTHS, selection=choice
        )
        self.assertEqual((text, choice), ({}, {}))
        text, _, calls, choice = run_chain(
            [{}, gem(v=False), TimeoutError(), {}, gem(v=False)]
        )
        self.assertEqual([m for m, _ in calls], [CLAUDE, PRIMARY, PRIMARY, SOL, LITE])
        self.assertEqual((text, choice), ({}, {}))

    def test_line_evidence_belongs_to_selected_scan(self):
        reads = []

        def lines(index):
            reads.append(index)
            return []

        d.chain(
            EXPECTED,
            SCANS,
            lambda *_: mock(CLAUDE) | {"selectedSource": 2},
            LENGTHS,
            d.MAARIV,
            lines,
        )
        self.assertEqual(reads, [1])

    def test_corrupt_selected_scan_and_locked_sources(self):
        from unittest.mock import patch

        from analyze import keys

        rows = ["..."] * 3
        expected = keys(rows)
        local = {k: "מקומי (3)" for k in d.slots(rows)}
        result = {
            "grid": {"rows": rows},
            "keys": expected,
            "segments": {},
            "grid_only": False,
            "hash": "original",
            "issue": "GALLERY:20261225",
            "route": "publisher",
            "manual": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "input"
            folder.mkdir()
            root = Path(tmp) / "replay"
            directory = root / folder.name
            directory.mkdir(parents=True)
            (folder / "page.png").write_bytes(SCANS[0])
            (directory / "page-2.png").write_bytes(SCANS[1])
            (directory / "sources.json").write_text(
                json.dumps(
                    {
                        "issue": result["issue"],
                        "hash": "original",
                        "pages": [hashlib.sha256(x).hexdigest() for x in SCANS[:2]],
                    }
                )
            )
            reply = {"selectedSource": 2}
            for side, field in zip("HV", ["across", "down"], strict=True):
                reply[field] = [
                    {"number": int(k[1:]), "clue": "מרוחק (3)"} for k in expected[side]
                ]
            (directory / (CLAUDE + ".json")).write_text(json.dumps(reply))
            for manual in [[], ["H1"]]:
                (folder / "result.json").write_text(
                    json.dumps(result | {"manual": manual})
                )
                with (
                    patch(
                        "analyze.analyze", side_effect=ValueError("no_grid")
                    ) as locate,
                    patch.object(d, "local_text", return_value=local),
                    patch.object(d, "assess", return_value=({}, [])),
                ):
                    a = d.process(folder, None, root, {}, engine="stub")
                self.assertEqual(locate.call_count, 0 if manual else 1)
                self.assertEqual(a["source"], "tesseract")
                self.assertNotIn("selection", a)
                self.assertEqual(set(a["candidate"]["clues"].values()), {"מקומי (3)"})
                self.assertEqual((folder / "page.png").read_bytes(), SCANS[0])

    @unittest.skipUnless(ENGINE, "private QA helper")
    def test_linked_pair_survives_unrelated_repair(self):
        from analyze import keys
        from test_parity import ROWS

        expected = keys(ROWS)
        main, other = expected["H"][:2]
        missing = expected["V"][-1]
        original = {k: "בדיקה (13)" for k in d.slots(ROWS)}
        original[main] = f'עם "{other[1:]} מאוזן" בדיקה (13,13)'
        original[other] = f'ראו "{main[1:]} מאוזן"'

        def result(repair):
            body = {}
            for side, field in zip("HV", ["horizontal", "vertical"], strict=True):
                body[field] = [
                    {"number": int(k[1:]), "text": original[k]}
                    for k in expected[side]
                    if (k == missing) == repair
                ]
            return gem(**body)

        responses = iter([{}, result(False), result(True)])
        text, log = d.chain(
            expected,
            SCANS[:1],
            lambda *_: next(responses),
            d.slots(ROWS),
            engine=ENGINE,
            rows=ROWS,
        )
        self.assertEqual(text, original)
        self.assertEqual(log[-2:], [[PRIMARY, "repair"], [PRIMARY, "accepted"]])
