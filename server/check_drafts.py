"""Read-only checks against the Kotlin wire format and matched publisher files."""

import argparse
import base64
import html
import io
import json
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from analyze import keys
from audit import structured
from sources import RETIRED_ISSUES


def java(engine, entry, data, *args):
    return subprocess.run(
        [
            "java",
            "-Xmx256m",
            "-cp",
            engine,
            "com.example.hebrewcrossword." + entry,
            *args,
        ],
        input=data,
        text=True,
        timeout=30,
        capture_output=True,
        check=True,
    ).stdout.splitlines()


def verify_press(engine, image, article, rows):
    """Verify the publisher image independently from the Groups scan. No writes."""
    paragraphs = json.loads(article)["paragraphs"]
    if not 3 <= len(paragraphs) <= 80 or any(
        not isinstance(p, dict) for p in paragraphs
    ):
        raise ValueError("invalid article")
    if any(
        not isinstance(p.get(k) or "", str)
        for p in paragraphs
        for k in ("type", "text", "imageId")
    ):
        raise ValueError("invalid paragraph")
    if any(
        sum((p.get("text") or "").strip() == title for p in paragraphs) > 1
        for title in ("מאוזן:", "מאונך:")
    ):
        raise ValueError("ambiguous section")
    fields = [
        ":".join(
            base64.b64encode((p.get(k) or "").encode()).decode()
            for k in ("type", "text", "imageId")
        )
        for p in paragraphs
    ]
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "source.png"
        with Image.open(io.BytesIO(image)) as src:
            if not (
                400 <= src.width <= 4500
                and 400 <= src.height <= 4500
                and src.width * src.height <= 12000000
            ):
                raise ValueError("invalid publisher dimensions")
            src.convert("RGB").save(page)
        output = java(
            engine, "pressreaderengine.PublisherCheck", "\n".join(fields), str(page)
        )
    boundary = next(
        (i for i, line in enumerate(output[1:], 1) if ":" not in line), len(output)
    )
    if (
        not output
        or not output[0].startswith("VERIFIED ")
        or not rows
        or output[boundary:] != rows
    ):
        raise ValueError("unverified publisher grid")
    found = {}
    for line in output[1:boundary]:
        key, encoded = line.split(":", 1)
        if key in found:
            raise ValueError("duplicate publisher clue")
        found[key] = base64.b64decode(encoded, validate=True).decode()
    if set(found) != {
        k[0] + "_" + k[1:] for group in keys(rows).values() for k in group
    }:
        raise ValueError("publisher keys")
    return output[0], found


def publisher(engine, kind, data, rows, image=None):
    if kind == "json":
        if not image:
            raise ValueError("missing publisher grid")
        return verify_press(engine, image, data, rows)[1]
    official, expected = structured(kind, data)
    if (official and rows != official) or keys(rows) != expected:
        raise ValueError("publisher mismatch")
    found = {}
    if kind == "html":
        s = data.decode("cp1255")
        for d, title in [("H", "אופקי:"), ("V", "אנכי:")]:
            block = s.split(title, 1)[1].split("</td>", 1)[0]
            for line in re.sub("<[^>]+>", "", block).splitlines():
                m = re.fullmatch(r"([0-9]+)\.\s*(.+)", line.strip())
                if m:
                    found[d + "_" + m[1]] = html.unescape(m[2])
    if set(found) != {k[0] + "_" + k[1:] for k in expected["H"] + expected["V"]}:
        raise ValueError("missing printed numbers")
    return found


def inventory(review, state):
    with sqlite3.connect(
        (state / "sources.db").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        meta = {
            issue: (kind, data)
            for issue, kind, data in db.execute(
                "select issue,kind,data from files join blobs using(hash) where kind in ('html','json')"
            )
        }
        images = {
            i: data
            for i, data in db.execute(
                "select issue,data from files join blobs using(hash) where route='pressreader' and kind!='json'"
            )
        }
    refs = {}
    for p in review.glob("*/result.json"):
        result = json.loads(p.read_text())
        if result["issue"] in meta and not result["grid_only"]:
            rows = result["grid"]["rows"]
            if refs.setdefault(result["issue"], rows) != rows:
                raise ValueError("multiple grid layouts")
    return meta, refs, images


def check(drafts, engine, review, state):
    meta, refs, images = inventory(review, state)
    with sqlite3.connect(
        (drafts / "drafts.db").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        items = dict(db.execute("select input_id,draft from drafts"))
    records = []
    total = unknown = 0
    for p in review.glob("*/result.json"):
        r = json.loads(p.read_text())
        if r["issue"] in RETIRED_ISSUES:
            items.pop(p.parent.name, None)
            continue
        if r["grid_only"]:
            continue
        item = json.loads(items.pop(p.parent.name))
        c = item["candidate"]
        if (
            not c
            or not item["review"]
            or item["hash"] != r["hash"]
            or item["issue"] != r["issue"]
        ):
            raise ValueError("source")
        if (
            c["schema"] != 1
            or c["parserSchema"] != 2
            or c["blocked"] != "".join(r["grid"]["rows"])
            or c["issueKey"] not in (None, r["issue"])
        ):
            raise ValueError("schema")
        if not all(v.strip() and len(v) <= 4000 for v in c["clues"].values()):
            raise ValueError("text")
        records.append(
            f"{c['rows']} {c['cols']} {c['blocked']} {c['gridSignature']} "
            + ",".join(c["clues"])
        )
        total += len(c["clues"])
        unknown += c["issueKey"] is None
        if r["issue"] in meta:
            truth = publisher(
                engine, *meta[r["issue"]], refs[r["issue"]], images.get(r["issue"])
            )

            def letters(s):
                return re.sub("[^א-ת]", "", s)

            same = sum(letters(s) == letters(c["clues"][k]) for k, s in truth.items())
            print(r["issue"], "same Hebrew letters", same, "of", len(truth))
    if (
        not records
        or items
        or java(engine, "WireCheck", "\n".join(records)) != ["ok"] * len(records)
    ):
        raise ValueError("wire check")
    print(
        "Kotlin checked",
        len(records),
        "grids",
        total,
        "clues",
        "unresolved issue IDs",
        unknown,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for opt in ("drafts", "engine", "review", "state"):
        p.add_argument("--" + opt, type=Path, required=True)
    check(**vars(p.parse_args()))
