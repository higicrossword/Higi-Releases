"""Exercise two-image routing and partial repair on private snapshots.

All model results are synthetic protocol fixtures. This test does not measure
recognition accuracy and never persists a generated transcript.
"""

import argparse
import io
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from PIL import Image

import analyze
import decode
from private_job import digest, restore


def fixture(folder, directory, result):
    page = (folder / "page.png").read_bytes()
    alt = directory / "page-2.png"
    with Image.open(io.BytesIO(page)) as im:
        im.convert("L").save(alt, compress_level=1)
    (directory / "sources.json").write_text(
        json.dumps(
            {
                "issue": result["issue"],
                "hash": result["hash"],
                "pages": [result["page"], digest(alt.read_bytes())],
            }
        )
    )
    initial = {"selected_image": 2, "printed_counts": {}}
    repair = {}
    sizes = decode.slots(result["grid"]["rows"])
    for direction, field in zip("HV", ["horizontal", "vertical"], strict=True):
        items = [
            {
                "number": int(k[1:]),
                "text": "בדיקת מסלול",
                "lengths_right_to_left": [sizes[k]],
            }
            for k in result["keys"][direction]
        ]
        initial["printed_counts"][field] = len(items)
        initial[field] = items[1:]
        repair[field] = items[:1]
    for suffix, body in [("", initial), (".repair", repair)]:
        (directory / (decode.MODELS[1] + suffix + ".json")).write_text(
            json.dumps(
                {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": json.dumps(body)}]},
                        }
                    ]
                }
            )
        )


def audit(private, engine, tessdata):
    uri = (private / "private.db").resolve().as_uri() + "?mode=ro"
    total = clues = segments = 0
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for (
            grid,
            draft,
        ) in db.execute("""select result,draft from versions v join grids g on v.analysis=g.id
        where v.rowid in (select max(rowid) from versions group by issue,route) order by v.issue"""):
            r = json.loads(grid)
            if r.get("manual") or r["grid_only"]:
                continue
            original = json.loads(draft)["candidate"]
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / "case"
                folder.mkdir()
                directory = Path(tmp) / "replay" / "case"
                directory.mkdir(parents=True)
                restore(db, r, folder)
                (folder / "result.json").write_text(grid)
                fixture(folder, directory, r)
                a = decode.process(folder, tessdata, directory.parent, {}, engine)
                if not (
                    a
                    and a["source"] == "replay"
                    and a["selection"]["index"] == 1
                    and not a["warnings"]
                    and not a["missing"]
                    and not a["selection"]["missing"]
                    and a["attempts"][-2:]
                    == [[decode.MODELS[1], "repair"], [decode.MODELS[1], "accepted"]]
                    and a["candidate"]["blocked"] == original["blocked"]
                    and a["candidate"]["gridSignature"] == original["gridSignature"]
                ):
                    raise ValueError(
                        "routing or grid validation failed for " + r["issue"]
                    )
                seg = a["selection"]["segments"]
                if (
                    analyze.exclusive(seg, {}) != seg
                    or digest((folder / "page.png").read_bytes()) != r["page"]
                ):
                    raise ValueError("overlap or changed page")
                total += 1
                clues += len(seg)
                segments += sum(map(len, seg.values()))
    if not total:
        raise ValueError("no eligible drafts")
    print(json.dumps({"pages": total, "clues": clues, "segments": segments}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("private", "engine", "tessdata"):
        parser.add_argument("--" + arg, type=Path, required=True)
    audit(**vars(parser.parse_args()))
