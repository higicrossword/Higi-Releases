"""Cross-check local results against independent routes and optional phone QA logs."""

import argparse
import json
import re
import sqlite3
from pathlib import Path

from analyze import exclusive, keys
from sources import RETIRED_ISSUES, active_rows


def structured(kind, data):
    if kind == "html":
        s = data.decode("cp1255", errors="replace")
        rows = []
        for line in re.findall(r"<tr>(.*?)</tr>", s, re.IGNORECASE | re.DOTALL):
            cells = re.findall(r"<td\b(.*?)</td>", line, re.IGNORECASE | re.DOTALL)
            if len(cells) >= 7:
                rows.append("".join("#" if "b.gif" in cell else "." for cell in cells))
        found = {}
        for d, title in [("H", "אופקי:"), ("V", "אנכי:")]:
            block = s.split(title, 1)[1].split("</td>", 1)[0]
            found[d] = [
                d + n
                for n in re.findall(
                    r"^\s*([0-9]+)\.", re.sub("<[^>]+>", "", block), re.MULTILINE
                )
            ]
        return rows, found
    paragraphs = json.loads(data)["paragraphs"]
    found = {}
    for i, p in enumerate(paragraphs):
        for d, title in [("H", "מאוזן:"), ("V", "מאונך:")]:
            if p.get("text", "").strip() == title:
                found[d] = [
                    d + n for n in re.findall(r"\.(\d+)", paragraphs[i + 1]["text"])
                ]
    return None, found


def audit(state, output, phone):
    with sqlite3.connect(
        (state / "sources.db").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        meta = {
            issue: structured(kind, data)
            for issue, kind, data in db.execute(
                "select issue,kind,data from files join blobs using(hash) where kind in ('html','json')"
            )
        }
        pending = active_rows(
            db.execute(
                "select issue,route,hash from files where kind not in ('html','json')"
            )
        )
        pending = set(pending)
    refs = {}
    if phone:
        for issue, a, b, h, v in re.findall(
            r"SERIES_QA.*? result issue=(\S+).*?success=true.*?grid=(\d+)x(\d+) h=(\d+) v=(\d+)",
            phone.read_text(errors="replace"),
        ):
            refs[issue] = tuple(map(int, (a, b, h, v)))
    checked = 0
    grids = {}
    total = covered = full = visual = 0
    errors = []
    for path in sorted(output.glob("*/result.json")):
        result = json.loads(path.read_text())
        issue = result["issue"]
        if issue in RETIRED_ISSUES:
            continue
        pending.remove((issue, result["route"], result["hash"]))
        rows = result["grid"]["rows"]
        k = keys(rows)
        if rows != grids.setdefault(issue, rows):
            errors.append((issue, "routes"))
        if issue in refs:
            checked += 1
            if refs[issue] != (len(rows), len(rows[0]), len(k["H"]), len(k["V"])):
                errors.append((issue, "phone_counts"))
        if issue in meta:
            reference, expected = meta[issue]
            if reference and rows != reference:
                errors.append((issue, "publisher_grid"))
            if expected != k:
                errors.append((issue, "publisher_numbers"))
        seg = result["segments"]
        if exclusive(seg, {}) != seg:
            errors.append((issue, "overlap"))
        for key, parts in seg.items():
            for i in range(len(parts)):
                if not (path.parent / f"{key}-{i}.png").is_file():
                    errors.append((issue, "missing_png"))
        if not result["grid_only"]:
            visual += 1
            total += sum(map(len, k.values()))
            covered += len(seg)
            full += not result["missing"]
            if result["missing"]:
                print(issue, result["missing"])
    print(
        {
            "issues": len(grids),
            "visual": visual,
            "complete_sets": full,
            "candidates": covered,
            "expected": total,
            "phone_counts": checked,
            "structured": len(meta),
            "pending": len(pending),
            "unpaired": sorted(meta.keys() - grids.keys()),
            "errors": errors,
        }
    )
    return int(bool(errors or pending or not grids or meta.keys() - grids.keys()))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for opt in ("state", "output", "phone"):
        p.add_argument("--" + opt, type=Path, required=opt != "phone")
    raise SystemExit(audit(**vars(p.parse_args())))
