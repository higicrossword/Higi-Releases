"""A single bounded scan. Use a persistent private state directory between runs."""

import argparse
import hashlib
import hmac
import json
import os
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import sources as s


def event(status, **fields):
    print(
        json.dumps(
            dict(
                at=datetime.now(UTC).isoformat(timespec="seconds"),
                status=status,
                **fields,
            ),
            sort_keys=True,
        ),
        flush=True,
    )


def reason(exc):
    if isinstance(exc, s.Invalid):
        return str(exc)
    if isinstance(exc, s.error.HTTPError):
        return "http_" + str(exc.code)
    return type(exc).__name__


class Store:
    def __init__(self, root):
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(
            root / "sources.db", timeout=20, check_same_thread=False
        )
        self.lock = threading.Lock()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS origin(issue TEXT,route TEXT,title TEXT,thread TEXT,PRIMARY KEY(issue,route));
            CREATE TABLE IF NOT EXISTS blobs(hash TEXT PRIMARY KEY, data BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS files(issue TEXT,route TEXT,kind TEXT,hash TEXT,
                added TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(issue,route,kind));
        """)

    def ingest(self, issue, route, loader, origin=None):
        with self.lock:
            if self.db.execute(
                "SELECT 1 FROM files WHERE issue=? AND route=?", (issue, route)
            ).fetchone():
                return "cached"
        files = loader()
        s.check(files and all(files.values()), "empty")
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute(
                "SELECT 1 FROM files WHERE issue=? AND route=?", (issue, route)
            ).fetchone():
                return "cached"
            status = (
                "supplement"
                if self.db.execute(
                    "SELECT 1 FROM files WHERE issue=?", (issue,)
                ).fetchone()
                else "new"
            )
            if origin:
                self.db.execute(
                    "INSERT INTO origin VALUES(?,?,?,?)", (issue, route, *origin)
                )
            for kind, b in files.items():
                digest = hashlib.sha256(b).hexdigest()
                self.db.execute("INSERT OR IGNORE INTO blobs VALUES (?,?)", (digest, b))
                self.db.execute(
                    "INSERT INTO files(issue,route,kind,hash) VALUES (?,?,?,?)",
                    (issue, route, kind, digest),
                )
            return status


def scan(store, today):
    tasks = {}
    failed = []

    def add(series, number, route, loader, origin=None):
        tasks.setdefault((series + ":" + number, route), []).append((loader, origin))

    def groups():
        rows = s.listing(s.get(s.GROUP).decode())
        for key, title in rows.items():
            pair = s.classify(title, key)
            if pair:
                add(*pair, "group", partial(s.group_file, key, pair), (title, key))
        s.check(any(route == "group" for _, route in tasks), "no_group_issues")

    def higayon():
        issue, url = s.sechel()
        add("SECHEL", issue, "html", partial(s.structured, url))

    def publisher():
        day, url = s.gallery()

        def download():
            data = s.get(url, s.IMAGE)
            return {s.media(data): data}

        add("GALLERY", day.strftime("%Y%m%d"), "publisher", download)

    # Independent of group availability, including the first scan on Friday.
    last_friday = today - timedelta(days=(today.weekday() - 4) % 7)
    dates = {last_friday.strftime("%Y%m%d")}
    for name, discover in [
        ("group", groups),
        ("html", higayon),
        ("publisher", publisher),
    ]:
        try:
            discover()
        except Exception as exc:  # noqa: BLE001 - isolate publishers and sanitize logs
            event("discovery_error", route=name, reason=reason(exc))
            failed.append(name)
    dates.update(
        key.split(":")[1] for key, _ in tasks if key.startswith("ISRAEL_HAYOM_BIRMAN:")
    )
    for day in sorted(dates):
        add("ISRAEL_HAYOM_BIRMAN", day, "pressreader", partial(s.israel, day))

    def work(task):
        (issue, route), loaders = task
        for loader, origin in loaders:
            try:
                status = store.ingest(issue, route, loader, origin)
                event(status, issue=issue, route=route, alternatives=len(loaders) - 1)
                return issue, status
            except Exception as exc:  # noqa: BLE001 - isolate publishers and sanitize logs
                event("candidate_error", issue=issue, route=route, reason=reason(exc))
        return issue, "failed"

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(work, tasks.items()))
    ok = {key for key, status in results if status != "failed"}
    missing = sorted(s.REQUIRED - {key.split(":")[0] for key in ok})
    errors = sum(status == "failed" for _, status in results)
    summary = dict(
        issues=len(ok),
        missing=missing,
        discovery_errors=failed,
        failed_routes=errors,
        **{
            k: sum(status == k for _, status in results)
            for k in ("new", "cached", "supplement")
        },
    )
    summary["degraded"] = bool(errors or failed or missing)
    event("summary", **summary)
    return summary


def run(store):
    return scan(store, datetime.now(ZoneInfo("Asia/Jerusalem")).date())


def local_server(store, port, token):
    if len(token) < 32 or not token.isascii() or not token.isalnum():
        raise ValueError(
            "Use a random hexadecimal HIGI_SCAN_TOKEN of at least 32 characters"
        )
    busy = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass  # never log authorization headers, paths or queries

        def reply(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.path != "/scan":
                return self.reply(404, {})
            supplied = self.headers.get("Authorization", "").encode("latin1")
            if not hmac.compare_digest(supplied, ("Bearer " + token).encode()):
                return self.reply(401, {})
            if not busy.acquire(blocking=False):
                return self.reply(409, {"busy": True})
            try:
                summary = run(store)
            except Exception as exc:  # noqa: BLE001 - isolate publishers and sanitize logs
                return self.reply(500, {"error": reason(exc)})
            finally:
                busy.release()
            self.reply(200, summary)

    class Server(ThreadingHTTPServer):
        daemon_threads = False

    return Server(("127.0.0.1", port), Handler)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument(
        "--listen", type=int, help="Local HTTP port. Default is a single scan."
    )
    args = parser.parse_args()
    store = Store(args.state)
    try:
        if args.listen is None:
            return int(run(store)["degraded"])
        with local_server(
            store, args.listen, os.getenv("HIGI_SCAN_TOKEN", "")
        ) as server:
            event("listening", port=server.server_port)
            server.serve_forever()
    finally:
        store.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
