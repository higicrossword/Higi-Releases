"""Realtime Database REST adapter restricted to isolated emulator test fixtures.

A fixture is the common ancestor for all six logical paths. Never run this
snapshot transaction against a production root or a tree with priorities.
"""

import http.client
import json
import re
import secrets

from fallback import PHONE, conflict, digest


class EmulatorStore:
    def __init__(self, port, fixture=None):
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("local emulator port")
        self.port = port
        self.fixture = secrets.token_hex(16) if fixture is None else fixture
        if not re.fullmatch("[a-f0-9]{32}", self.fixture):
            raise ValueError("invalid fixture")

    def _request(self, method, body=None, etag=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        headers = {"X-Firebase-ETag": "true"}
        if method == "PUT":
            if not etag:
                raise ValueError("missing etag")
            headers["If-Match"] = etag
            headers["Content-Type"] = "application/json"
        try:
            conn.request(
                method,
                f"/qa/{self.fixture}.json?ns=demo-higi-fallback",
                None if body is None else json.dumps(body, allow_nan=False).encode(),
                headers,
            )
            reply = conn.getresponse()
            raw = reply.read()
            if reply.getheader("X-Firebase-Project-Id") != "demo-higi-fallback":
                raise OSError("wrong project")
            if reply.status == 412 and method == "PUT":
                return None
            if reply.status != 200:
                raise OSError("database unavailable")
            return json.loads(raw), reply.getheader("ETag")
        except http.client.HTTPException as exc:
            raise OSError("emulator protocol") from exc
        finally:
            conn.close()

    def create_if_clear(self, target, record):
        for _ in range(4):
            tree, tag = self._request("GET")
            if tree is None:
                tree = {}
            if not isinstance(tree, dict) or not tag:
                return "unknown_state"
            for branch in ("canonicalPuzzles", *PHONE):
                nodes = tree.get(branch, {})
                if not isinstance(nodes, dict):
                    return "unknown_state"
                for node, data in nodes.items():
                    reason = conflict(target, branch, node, data)
                    if reason:
                        return reason
            tree.setdefault("canonicalPuzzles", {})[digest(target.source.encode())] = (
                record
            )
            if self._request("PUT", tree, tag) is not None:
                return "created"
        return "unconfirmed"


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    from fallback import check

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--private", type=Path, required=True)
    args = parser.parse_args()
    check(args.state, args.private, EmulatorStore(args.port))
