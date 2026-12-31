"""Server-side handoff. Local QA stores only."""

import argparse
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from analyze import exclusive
from decode import payload, slots, warnings
from private_job import bind, digest, packed, source_db
from sources import RETIRED_ISSUES


@dataclass(frozen=True)
class Target:
    issue: str
    source: str
    image_hash: str
    aliases: tuple[str, ...]
    # Set by a trusted source resolver only after checking variant and legacy routes.
    resolved: bool = False
    thread: str = ""  # normalized conversationIdentity used by weeklyOverrides
    physical: tuple[str, ...] = ()

    def paths(self):
        paths = {digest(s.encode()) for s in (self.issue, self.source, *self.aliases)}
        if self.thread:
            paths.add(digest((self.issue + "\n" + self.thread).encode()))
        return paths.union(self.physical)


def validated(target, draft, result):
    """Rebuild a clean text-only record. Never forward arbitrary draft fields."""
    if (
        not target.resolved
        or not target.issue
        or not target.source.startswith(target.issue + ":v:")
        or not re.fullmatch("[0-9a-f]{24}", target.source[len(target.issue) + 3 :])
        or not re.fullmatch("[0-9a-f]{64}", target.image_hash)
        or draft["issue"] in RETIRED_ISSUES
        or draft["issue"] != result["issue"]
        or draft["hash"] != target.image_hash
        or result["hash"] != target.image_hash
        or draft["identity"]["status"] not in ("matched", "catalog")
        or draft["identity"]["issueKey"] != target.issue
        or draft["identity"]["sourceKey"] != target.source
        or draft["review"] is not False
        or result["review"] is not False
        or draft["missing"]
        or draft["warnings"]
        or draft.get("length_review")
        or draft.get("selection")
        or draft["partial"]
        or result["manual"]
        or result["missing"]
        or result["grid_only"]
    ):
        return None
    c = draft["candidate"]
    rows = result["grid"]["rows"]
    if len(rows) <= 6 and len(rows[0]) <= 6:
        return None
    lengths = slots(rows)
    boxes = result["segments"]
    if not lengths or set(boxes) != set(lengths) or exclusive(boxes, {}) != boxes:
        return None
    if set(c["clues"]) != {k[0] + "_" + k[1:] for k in lengths}:
        return None
    text = {k.replace("_", ""): v for k, v in c["clues"].items()}
    if any(
        not isinstance(v, str) or len(v) > 4000 or not re.search("[א-ת]", v)
        for v in text.values()
    ) or warnings(text, lengths):
        return None
    clean = payload(result, text)
    clean["issueKey"] = target.issue
    if c != clean:
        return None
    # The phone looks up the source variant, not just the dated catalogue key.
    clean["issueKey"] = target.source
    return clean


PHONE = (
    "canonicalProcessing",
    "canonicalAiAttempts",
    "decodeFailures",
    "withdrawnWeekly",
    "weeklyOverrides",
)


def conflict(target, branch, node, data):
    if not isinstance(data, dict):
        return "unknown_state"
    keys = {target.issue, target.source, *target.aliases}
    for field in ("issueKey", "sourceKey", "legacySourceKey"):
        value = data.get(field, "")
        if not isinstance(value, str):
            return "unknown_state"
        if value in keys or value.startswith(target.issue + ":v:"):
            break
    else:
        if node not in target.paths():
            return None
    if branch == "canonicalPuzzles":
        return "preserved"
    return "phone_state" if branch in PHONE else "unknown_state"


class OfflineStore:
    """Local transaction model. Never use a live database or network client here."""

    def __init__(self, db):
        self.db = db
        db.execute(
            "CREATE TABLE IF NOT EXISTS qa_nodes(branch TEXT,node TEXT,body TEXT,PRIMARY KEY(branch,node))"
        )

    def create_if_clear(self, target, record):
        # Check the complete snapshot inside the same write transaction as insertion.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for branch, node, body in self.db.execute(
                "SELECT branch,node,body FROM qa_nodes"
            ):
                blocked = conflict(target, branch, node, json.loads(body))
                if blocked:
                    return blocked
            self.db.execute(
                "INSERT INTO qa_nodes VALUES('canonicalPuzzles',?,?)",
                (digest(target.source.encode()), packed(record)),
            )
        return "created"


def handoff(target, outcome, store):
    """Missing, in-flight and failed work have no visible side effect."""
    if outcome is None:
        return "regular"
    try:
        draft, result = outcome
        record = validated(target, draft, result)
        if record is None:
            return "regular"
        return store.create_if_clear(target, record)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        sqlite3.Error,
        OSError,
    ):
        # A transport timeout might have occurred after commit. Never undo or
        # replace a record. The phone's normal lookup determines what it sees.
        return "unconfirmed"


def finish(target, read_private, store):
    """Only completed work can approach shared storage. No lock on the phone path."""
    try:
        outcome = read_private()
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError):
        return "regular"
    return handoff(target, outcome, store)


def deliver(db, issue, route, target, store):
    """Consume one saved draft only for the exact requested page and binding."""

    def read():
        if issue in RETIRED_ISSUES:
            return None
        row = db.execute(
            "select v.draft,g.result from versions v join grids g on v.analysis=g.id where v.issue=? and v.route=? and v.hash=? order by v.rowid desc limit 1",
            (issue, route, target.image_hash),
        ).fetchone()
        if not row:
            return None
        draft, result = map(json.loads, row)
        if (
            result["route"] != route
            or draft["issue"] != issue
            or draft["identity"] != bind(db, issue, target.image_hash)
        ):
            return None
        return draft, result

    return finish(target, read, store)


def check(state, private, emulator=None):
    counts = Counter()
    uri = (private / "private.db").resolve().as_uri() + "?mode=ro"
    with (
        closing(source_db(state)) as src,
        closing(sqlite3.connect(uri, uri=True)) as db,
        closing(sqlite3.connect(":memory:")) as mem,
    ):
        store = emulator or OfflineStore(mem)
        db.execute("BEGIN")
        for issue, route, h in src.execute(
            "select issue,route,hash from files where kind not in ('html','json') and route!='pressreader'"
        ):
            if issue in RETIRED_ISSUES:
                continue
            identity = bind(db, issue, h)
            target = Target(
                identity["issueKey"] or "", identity["sourceKey"] or "", h, ()
            )
            counts[deliver(db, issue, route, target, store)] += 1
            # Verify review gating independently from unresolved source mapping.
            if identity["sourceKey"] and identity["issueKey"]:
                verified = Target(
                    identity["issueKey"], identity["sourceKey"], h, (), True
                )
                if deliver(db, issue, route, verified, store) != "regular":
                    raise ValueError("review draft escaped")
        if (
            (emulator is not None and emulator._request("GET")[0] is not None)
            or (
                emulator is None
                and mem.execute("SELECT count(*) FROM qa_nodes").fetchone()[0]
            )
            or not counts
            or set(counts) != {"regular"}
        ):
            raise ValueError("unexpected handoff")
    print(dict(counts))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("state", "private"):
        p.add_argument("--" + name, type=Path, required=True)
    check(**vars(p.parse_args()))
