"""Validate the latest local draft per source without contacting any provider."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from analyze import exclusive
from check_drafts import java, publisher
from decode import assess, slots
from private_job import bind, blob, digest, source_db
from sources import RETIRED_ISSUES


def audit(state, private, engine):
    with (
        closing(source_db(state)) as src,
        closing(
            sqlite3.connect(
                (private / "private.db").resolve().as_uri() + "?mode=ro", uri=True
            )
        ) as db,
    ):
        if db.execute("pragma integrity_check").fetchone() != ("ok",):
            raise ValueError("integrity")
        records = []
        counts = Counter()
        names = Counter()
        db.execute("begin")
        for issue, route, h in src.execute(
            "select issue,route,hash from files where kind not in ('html','json') and route!='pressreader'"
        ):
            if issue in RETIRED_ISSUES:
                continue
            pair = db.execute(
                """select v.draft,g.result from versions v join grids g on v.analysis=g.id
                where v.issue=? and v.route=? and v.hash=? order by v.rowid desc limit 1""",
                (issue, route, h),
            ).fetchone()
            if not pair:
                raise ValueError("missing version")
            item, result = map(json.loads, pair)
            identity = bind(db, issue, h)
            c = item["candidate"]
            if item["identity"] != identity or c["issueKey"] != identity["issueKey"]:
                raise ValueError("identity")
            if (
                not item["review"]
                or item["missing"]
                or item["issue"] != issue
                or result["issue"] != issue
                or result["route"] != route
                or result["hash"] != h
                or item["hash"] != h
            ):
                raise ValueError("provenance")
            if (
                c["schema"] != 1
                or c["parserSchema"] != 2
                or c["blocked"] != "".join(result["grid"]["rows"])
            ):
                raise ValueError("grid")
            if not all(v.strip() and len(v) <= 4000 for v in c["clues"].values()):
                raise ValueError("text")
            page = result["page"]
            if (
                digest(
                    db.execute(
                        "select png from pages where hash=?", (page,)
                    ).fetchone()[0]
                )
                != page
            ):
                raise ValueError("corrupt page")
            segments = result["segments"]
            if exclusive(segments, {}) != segments:
                raise ValueError("overlap")
            lengths = slots(result["grid"]["rows"])
            records.append(
                f"{c['rows']} {c['cols']} {c['blocked']} {c['gridSignature']} "
                + ",".join(c["clues"])
                + " "
                + ",".join(str(lengths[k.replace("_", "")]) for k in c["clues"])
            )
            flags, links = assess(
                {k.replace("_", ""): v for k, v in c["clues"].items()},
                result["grid"]["rows"],
                engine,
            )
            if "links" in item and (
                item["links"] != links or item["warnings"] != flags
            ):
                raise ValueError("changed logical validation")
            counts["linked_groups"] += sum(
                all(k not in flags for k in group["members"]) for group in links
            )
            if item.get("metadata") and item["metadata"][0] == "json":
                (peer,) = src.execute(
                    "select hash from files where issue=? and route='pressreader' and kind!='json'",
                    (issue,),
                ).fetchall()
                (article,) = src.execute(
                    "select hash from files where issue=? and route='pressreader' and kind='json'",
                    (issue,),
                ).fetchall()
                if article[0] != item["metadata"][1] or c["clues"] != publisher(
                    engine,
                    "json",
                    blob(src, article[0]),
                    result["grid"]["rows"],
                    blob(src, peer[0]),
                ):
                    raise ValueError("publisher verification")
                counts["pressreader_verified"] += 1
            for key, reading in item.get("length_review", {}).items():
                nums = reading["printed"]
                actual = c["clues"][key[0] + "_" + key[1:]]
                if (
                    item["source"] != "tesseract"
                    or not item["review"]
                    or key in result["manual"]
                    or key not in segments
                    or not nums
                    or any(type(n) != int or not 1 <= n <= 99 for n in nums)
                    or sum(nums) != lengths[key]
                    or type(reading["applied"]) != bool
                    or not reading["original"]
                ):
                    raise ValueError("invalid length evidence")
                if reading["applied"]:
                    if key in flags or not actual.endswith(
                        "(" + ",".join(map(str, nums)) + ")"
                    ):
                        raise ValueError("incorrect length edit")
                    counts["length_edits"] += 1
                elif key not in flags or actual != reading["original"]:
                    raise ValueError("unresolved length edit")
                counts["length_readings"] += 1
            counts.update(flags.values())
            counts[identity["status"]] += 1
            counts["clues"] += len(c["clues"])
            counts["segments"] += sum(map(len, segments.values()))
            if c["issueKey"]:
                names[c["issueKey"]] += 1
        if not records or java(engine, "WireCheck", "\n".join(records)) != ["ok"] * len(
            records
        ):
            raise ValueError("Kotlin")
        counts["versions"] = db.execute("select count(*) from versions").fetchone()[0]
        counts["active"] = len(records)
        counts["shared_ids"] = sum(n > 1 for n in names.values())
        print(json.dumps(counts, sort_keys=True))
        return counts


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("state", "private", "engine"):
        p.add_argument("--" + name, type=Path, required=True)
    audit(**vars(p.parse_args()))
