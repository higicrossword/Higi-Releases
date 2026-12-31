"""Read-only checks against the Kotlin wire format and matched publisher files."""

import argparse
import html
import json
import re
import sqlite3
import subprocess
from pathlib import Path

from analyze import keys
from audit import structured
from sources import RETIRED_ISSUES


def java(engine, entry, data):
    return subprocess.run(
        ["java", "-Xmx256m", "-cp", engine, "com.example.hebrewcrossword." + entry],
        input=data,
        text=True,
        timeout=30,
        capture_output=True,
        check=True,
    ).stdout.splitlines()


def publisher(engine, kind, data, rows):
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
    else:
        ps = json.loads(data)["paragraphs"]
        for i, p in enumerate(ps):
            for d, title in [("H", "מאוזן:"), ("V", "מאונך:")]:
                if p.get("text", "").strip() != title:
                    continue
                for line in java(
                    engine,
                    "pressreaderengine.Article",
                    ",".join(k[1:] for k in expected[d]) + "\n" + ps[i + 1]["text"],
                ):
                    num, text = line.split(" ", 1)
                    if d + "_" + num in found:
                        raise ValueError("duplicate")
                    found[d + "_" + num] = text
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
    refs = {}
    for p in review.glob("*/result.json"):
        result = json.loads(p.read_text())
        if result["issue"] in meta:
            rows = result["grid"]["rows"]
            if refs.setdefault(result["issue"], rows) != rows:
                raise ValueError("multiple grid layouts")
    return meta, refs


def check(drafts, engine, review, state):
    meta, refs = inventory(review, state)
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
            truth = publisher(engine, *meta[r["issue"]], refs[r["issue"]])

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
