"""Local incremental QA. Only --resolve-groups contacts public source pages."""

import argparse
import base64
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import analyze
import decode
import sources
from check_drafts import java, publisher


def digest(data):
    return hashlib.sha256(data).hexdigest()


def packed(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def source_db(state):
    return sqlite3.connect(
        (state / "sources.db").resolve().as_uri() + "?mode=ro", uri=True
    )


def identify(engine, thread, title, listing, page):
    url = sources.GROUP + "/c/" + thread
    encoded = base64.b64encode(listing).decode()
    lines = java(
        engine,
        "Identity",
        url + "\n" + " ".join(title.split()) + "\n" + encoded + "\n" + page,
    )
    if len(lines) != 1:
        return None
    issue, source = lines[0].split()
    if not re.fullmatch(r"[A-Za-z0-9_]+:[0-9]{8}", issue) or not re.fullmatch(
        re.escape(issue) + r":v:[0-9a-f]{24}", source
    ):
        return None
    return issue, source


def resolve(db, engine, records):
    pending = {
        (i, h)
        for i, r, k, h in records
        if r == "group" and i.split(":")[0] not in decode.DATED
    }
    pending -= set(db.execute("select issue,hash from identities"))
    if not pending:
        return
    listing = sources.get(sources.GROUP)
    matches = {}
    for thread, title in sources.listing(listing.decode()).items():
        pair = sources.classify(title, thread)
        if not pair:
            continue
        issue = ":".join(pair)
        if not any(i == issue for i, h in pending):
            continue
        try:
            page = sources.get(sources.GROUP + "/c/" + thread).decode()
            for link in sorted(
                sources.attachments(page), key=lambda u: ".pdf?" in u.lower()
            )[:4]:
                data = sources.get(link, "image/*,application/pdf")
                key = issue, digest(data)
                if key not in pending:
                    continue
                value = identify(engine, thread, title, listing, page)
                matches.setdefault(key, set()).add(value)
                break
        except (ValueError, OSError, subprocess.SubprocessError):
            print(issue, "unavailable thread", flush=True)
    with db:
        for (issue, h), values in matches.items():
            if len(values) == 1 and None not in values:
                canonical, source = values.pop()
                db.execute(
                    "insert or ignore into identities values(?,?,?,?)",
                    (issue, h, canonical, source),
                )


def bind(db, issue, h):
    series, number = issue.split(":", 1)
    if series in decode.DATED and re.fullmatch("[0-9]{8}", number):
        return {"issueKey": issue, "sourceKey": None, "status": "catalog"}
    row = db.execute(
        "select canonical,source from identities where issue=? and hash=?", (issue, h)
    ).fetchone()
    if not row:
        return {"issueKey": None, "sourceKey": None, "status": "unresolved"}
    canonical, source = row
    collision = (
        canonical.split(":")[0] in decode.DATED
        or db.execute(
            "select 1 from identities where canonical=? and issue!=?",
            (canonical, issue),
        ).fetchone()
    )
    return {
        "issueKey": None if collision else canonical,
        "sourceKey": source,
        "status": "conflict" if collision else "matched",
        "computed": canonical,
    }


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS identities(issue TEXT,hash TEXT,canonical TEXT,source TEXT,PRIMARY KEY(issue,hash));
    CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY,issue TEXT,route TEXT,hash TEXT,draft TEXT,analysis TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS pages(hash TEXT PRIMARY KEY,png BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS grids(id TEXT PRIMARY KEY,result TEXT NOT NULL);
    """)


def blob(src, h):
    data = src.execute("select data from blobs where hash=?", (h,)).fetchone()[0]
    if digest(data) != h:
        raise ValueError("bad hash")
    return data


def key(obj):
    return digest(packed(obj).encode())


def layout(db, src, record, engine, tessdata, locks, version, folder):
    issue, route, kind, h = record
    title = analyze.origin(src, issue, route)[0]
    identity = key([version, record, locks, title])
    row = db.execute("select result from grids where id=?", (identity,)).fetchone()
    if row:
        return json.loads(row[0]), identity
    data = blob(src, h)
    result = analyze.analyze(
        issue, route, kind, data, folder, engine, tessdata, locks, title
    )
    result["hash"] = h
    png = (folder / "page.png").read_bytes()
    page = digest(png)
    result["page"] = page
    db.execute("insert or ignore into pages values(?,?)", (page, png))
    db.execute("insert into grids values(?,?)", (identity, packed(result)))
    return result, identity


def restore(db, result, folder):
    png = db.execute(
        "select png from pages where hash=?", (result["page"],)
    ).fetchone()[0]
    if digest(png) != result["page"]:
        raise ValueError("page")
    (folder / "page.png").write_bytes(png)
    with analyze.Image.open(folder / "page.png") as im:
        page = im.convert("L")
        for k, boxes in result["segments"].items():
            if not re.fullmatch("[HV][0-9]+", k):
                raise ValueError("key")
            for n, box in enumerate(boxes):
                page.crop(box).save(folder / f"{k}-{n}.png")


def save(db, src, record, engine, tessdata, hints, version, metadata, peer, folder):
    issue, route, _kind, h = record
    version = key([version, analyze.origin(src, issue, route)])
    binding = bind(db, issue, h)
    locks = hints.get(h, {})
    ident = key([version, record, locks, metadata, peer, binding])
    if db.execute("select 1 from versions where id=?", (ident,)).fetchone():
        return "cached"
    result, grid_id = layout(db, src, record, engine, tessdata, locks, version, folder)
    if result["grid_only"]:
        raise ValueError("grid without page")
    if not (folder / "page.png").exists():
        restore(db, result, folder)
    (folder / "result.json").write_text(packed(result))
    official = {}
    if metadata:
        fmt, ref = metadata
        if peer and peer["rows"] != result["grid"]["rows"]:
            raise ValueError("different source grids")
        official[issue] = publisher(engine, fmt, blob(src, ref), result["grid"]["rows"])
    draft = decode.process(folder, tessdata, None, official)
    if not draft or draft["missing"]:
        raise ValueError("incomplete")
    draft["identity"] = binding
    draft["candidate"]["issueKey"] = binding["issueKey"]
    draft["metadata"] = metadata
    db.execute(
        "insert into versions(id,issue,route,hash,draft,analysis) values(?,?,?,?,?,?)",
        (ident, issue, route, h, packed(draft), grid_id),
    )
    return "saved"


def run(state, private, engine, tessdata, locks=None, resolve_groups=False):
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    if private.stat().st_mode & 0o077:
        raise PermissionError("use a private directory")
    hints = json.loads(locks.read_text()) if locks else {}
    version = key(
        [
            digest(p.read_bytes())
            for p in [
                engine,
                tessdata / "heb.traineddata",
                Path(__file__),
                Path(analyze.__file__),
                Path(decode.__file__),
                Path(publisher.__code__.co_filename),
            ]
        ]
    )
    with (
        closing(source_db(state)) as src,
        closing(sqlite3.connect(private / "private.db", timeout=180)) as db,
    ):
        init(db)
        src.execute("begin")
        records = src.execute(
            "select issue,route,kind,hash from files order by issue,route"
        ).fetchall()
        records = list(sources.active_rows(records))
        if resolve_groups:
            resolve(db, engine, records)
        meta = {i: (k, h) for i, r, k, h in records if k in ("html", "json")}
        pages = [
            x for x in records if x[2] not in ("html", "json") and x[1] != "pressreader"
        ]
        peers = {
            i: (i, r, k, h)
            for i, r, k, h in records
            if r == "pressreader" and k != "json"
        }
        failures = len({x[0] for x in records} - {x[0] for x in pages})
        for record in pages:
            issue = record[0]
            try:
                with db, tempfile.TemporaryDirectory(dir=private) as tmp:
                    db.execute("begin immediate")
                    folder = Path(tmp)
                    peer = None
                    if issue in peers:
                        sub = folder / "peer"
                        sub.mkdir()
                        peer = layout(
                            db, src, peers[issue], engine, tessdata, {}, version, sub
                        )[0]["grid"]
                    status = save(
                        db,
                        src,
                        record,
                        engine,
                        tessdata,
                        hints,
                        version,
                        meta.get(issue),
                        peer,
                        folder,
                    )
                print(issue, status, flush=True)
            except (
                ValueError,
                KeyError,
                IndexError,
                OSError,
                subprocess.SubprocessError,
                sqlite3.Error,
            ) as exc:
                print(issue, "failed", type(exc).__name__, flush=True)
                failures += 1
    return int(bool(failures or not pages))


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    for name in ("state", "private", "engine", "tessdata", "locks"):
        p.add_argument("--" + name, type=Path, required=name != "locks")
    p.add_argument("--resolve-groups", action="store_true")
    raise SystemExit(run(**vars(p.parse_args())))
