#!/usr/bin/env python3
"""Add ONLY the personal verified-progress branch to an existing RTDB rules document.

Offline preparation only. Never reads or writes a live Firebase project.
"""
import copy
import json
import pathlib
import sys

OWNER = "auth != null && auth.uid === $uid && auth.token.firebase.identities['google.com'][0] != null"
PUZZLE = "root.child('canonicalPuzzles').child($puzzleKey)"
CELL_WRITE = (
    OWNER
    + " && $puzzleKey.matches(/^[0-9a-f]{64}$/)"
    + " && $revision.matches(/^[1-9][0-9]{0,14}$/)"
    + " && " + PUZZLE + ".child('revision').isNumber()"
    + " && ('' + " + PUZZLE + ".child('revision').val()) === $revision"
    + " && $cellId.matches(/^([0-9]|[1-3][0-9])_([0-9]|[1-3][0-9])$/)"
    + " && newData.isString() && newData.val().matches(/^[אבגדהוזחטיכלמנסעפצקרשת]$/)"
    + " && (!data.exists() || data.val() === newData.val())"
)
BRANCH = {
    "$uid": {
        ".read": OWNER,
        "$puzzleKey": {
            "$revision": {
                "cells": {
                    "$cellId": {
                        ".write": CELL_WRITE,
                        ".validate": "newData.isString() && newData.val().matches(/^[אבגדהוזחטיכלמנסעפצקרשת]$/)"
                    }
                }
            }
        }
    }
}

def patch(before):
    if not isinstance(before, dict) or not isinstance(before.get("rules"), dict):
        raise ValueError("Not an RTDB rules document")
    rules = before["rules"]
    if rules.get(".read") is not False or rules.get(".write") is not False:
        raise ValueError("Root access must remain closed")
    if not isinstance(rules.get("canonicalPuzzles", {}).get("$puzzleKey"), dict):
        raise ValueError("Missing canonical puzzle rules")
    if "userProgress" in rules and rules["userProgress"] != BRANCH:
        raise ValueError("Unexpected existing userProgress; refusing overwrite")
    after = copy.deepcopy(before)
    after["rules"]["userProgress"] = copy.deepcopy(BRANCH)
    stripped = copy.deepcopy(after)
    if "userProgress" not in rules:
        del stripped["rules"]["userProgress"]
    assert stripped == before, "Existing rules changed"
    return after

def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: rules.py BASELINE.json CANDIDATE.json")
    src, dst = map(pathlib.Path, sys.argv[1:])
    if src.resolve() == dst.resolve():
        raise ValueError("Refusing to overwrite baseline")
    before = json.loads(src.read_text(encoding="utf-8-sig"))
    after = patch(before)
    dst.write_text(json.dumps(after, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("PASS: existing rules unchanged; only userProgress added; NOT DEPLOYED")

if __name__ == "__main__":
    main()
