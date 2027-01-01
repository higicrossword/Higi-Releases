"""Offline text drafts and replay-only provider chain. No network transport."""

import argparse
import hashlib
import itertools
import json
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

import length_ocr
import replay_images as images
from analyze import exclusive, keys
from sources import RETIRED_ISSUES

MODELS = ("claude-sonnet-5-6", "gemini-3.8-flash", "gpt-6-sol", "gemini-3.5-flash-lite")


def local_text(folder, result, tessdata):
    names = list(result["segments"])
    if not names:
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for k in names:
            parts = []
            for n in range(len(result["segments"][k])):
                with Image.open(folder / f"{k}-{n}.png") as image:
                    parts.append(image.convert("L"))
            w = max(p.width for p in parts)
            h = sum(p.height + 5 for p in parts)
            sheet = Image.new("L", (w, h), 255)
            y = 0
            for p in parts:
                sheet.paste(p, (w - p.width, y))
                y += p.height + 5
            path = Path(tmp) / f"{k}.png"
            factor = min(3, 2100 / w, 1500 / h)
            sheet = sheet.resize(
                (round(w * factor), round(h * factor)), Image.Resampling.LANCZOS
            )
            ImageOps.expand(sheet, border=20, fill=255).save(path)
            paths.append(str(path))
        index = Path(tmp) / "list.txt"
        index.write_text("\n".join(paths) + "\n")
        raw = subprocess.run(
            [
                "tesseract",
                index,
                "stdout",
                "--tessdata-dir",
                tessdata,
                "-l",
                "heb",
                "--psm",
                "6",
            ],
            capture_output=True,
            check=True,
            timeout=100,
        ).stdout.decode()
        pages = raw.split("\f")
        if len(pages) == len(names) + 1 and not pages[-1].strip():
            pages.pop()
        out = {}
        for k, text in zip(names, pages, strict=True):
            value = " ".join(text.split())
            value = re.sub(r"^\d{1,2}[.,]\s*", "", value)
            if not re.search("[א-ת]", value) and len(result["segments"][k]) == 1:
                raw_line = subprocess.run(
                    [
                        "tesseract",
                        folder / f"{k}-0.png",
                        "stdout",
                        "--tessdata-dir",
                        tessdata,
                        "-l",
                        "heb",
                        "--psm",
                        "7",
                    ],
                    capture_output=True,
                    check=True,
                    timeout=15,
                ).stdout.decode()
                value = re.sub(r"^\d{1,2}[.,]\s*", "", " ".join(raw_line.split()))
            if re.search("[א-ת]", value):
                out[k] = value
        return out


MAARIV = "MAARIV_ODED_ROZEN"


def wrapped(field, lines, number, clue, following):
    if re.search(r"[,;.]\s*[\r\n]|[\r\n]\s*[,;.]", field):
        return True

    def prose(value):
        return re.sub("[^א-ת]", "", re.sub(r"""\([א-ת"'׳״]{1,5}\)""", "", value))

    text = prose(clue)
    clean = [
        re.sub("[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", line).strip()
        for line in lines
    ]
    for end, start in itertools.pairwise(clean):
        tail = r"[()]\s*\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*[,;]\s*[^א-ת0-9()]*$"
        found = re.search(tail, end)
        if not found and start.startswith((",", ";")):
            found = re.search(tail, end + ",")
        if not found:
            continue
        before = end[: found.start()]
        prefix = prose(before)
        labels = re.findall(r"(?<!\d)(\d{1,2})\s*[.,:]\s*(?=[א-ת(])", before)
        n = min(12, len(text), len(prefix))
        if n < 4:
            continue
        hits = sum(a == b for a, b in zip(text[-n:], prefix[-n:]))
        if hits < n - 1 or (
            (not labels or int(labels[-1]) != number) and (n < 7 or hits != n)
        ):
            continue
        if re.match(r"^[^א-ת0-9]*\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*[()]", start) or (
            following
            and re.match(r"^[^א-ת0-9]*\d{1,3}\s+" + str(following) + r"\s*[.:,]", start)
        ):
            return True
    return False


def request(model, expected, page, series="", engine=None):
    group = images.pages(page)
    numbers = {d: sorted(int(k[1:]) for k in ks) for d, ks in expected.items()}
    if model not in MODELS:
        raise ValueError("model")
    if model.startswith("gemini"):
        if len(group) > 1:
            content = images.multi(group, numbers, series, engine)
        elif engine:
            from check_drafts import java

            data = "".join(",".join(map(str, numbers[d])) + "\n" for d in "HV")
            prompt = "\n".join(java(engine, "FullPrompt", data, series))
            if "lengths_right_to_left" not in prompt:
                raise ValueError("prompt")
        else:
            # Schema stub for offline fixtures without the private JVM.
            prompt = (
                "Hebrew clues only. Return printed_counts, horizontal and vertical arrays with number, text, lengths_right_to_left and independently read printed_lengths for each multi-part tuple. "
                + json.dumps(numbers)
            )
            if series == MAARIV:
                prompt += " Read printed tuple from left to right, joining wrapped parts within the clue."
        if len(group) == 1:
            content = [images.part(group[0]), {"text": prompt}]
        return gemini_request(model, content)
    return {
        **(
            {
                "title": "Maariv: length starts at the LEFT curved edge of each printed tuple. Scan toward its RIGHT edge. Ignore comma spacing. Join wrapped tuples only within the same clue."
            }
            if series == MAARIV
            else {}
        ),
        "language": "he",
        "readingDirection": "rtl",
        "images": [images.worker_image(raw) for raw in group[:3]],
        "acrossNumbers": numbers["H"],
        "downNumbers": numbers["V"],
        "model": model,
        "reasoningEffort": "low",
        "diagnosticModelOverride": False,
        "diagnosticPromptVariant": "current",
        "decodeFormat": "exact-clue-keys-text-v1",
        "geometry": False,
    }


def parts(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\(?\s*\d{1,2}(?:\s*,\s*\d{1,2})*\s*\)?", value
    ):
        raise ValueError("length")
    nums = [int(x) for x in re.findall(r"\d+", value)]
    if any(n < 1 or n > 40 for n in nums):
        raise ValueError("range")
    return nums


def spatial(row):
    def array(key):
        raw = row.get(key, [])
        if not isinstance(raw, list) or any(
            type(x) not in (str, int) or not re.fullmatch("[1-9][0-9]?", str(x).strip())
            for x in raw
        ):
            raise ValueError("length array")
        return [int(x) for x in raw]

    rtl = (
        array("lengths_right_to_left")
        if "lengths_right_to_left" in row
        else array("word_lengths_rtl")
    )
    printed = array("printed_lengths")
    if (printed or len(rtl) > 1) and printed != rtl[::-1]:
        raise ValueError("length verification")
    return rtl[::-1]


def gemini_request(model, content):
    return {
        "contents": [{"parts": content}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 16000 if model == MODELS[1] else 8192,
        },
    }


def unpack(model, body):
    if (
        not isinstance(body, dict)
        or body.get("model", model) != model
        or "error" in body
    ):
        raise ValueError("provider")
    gem = model.startswith("gemini")
    if gem:
        item = body["candidates"][0]
        if item["finishReason"] != "STOP":
            raise ValueError("incomplete")
        body = json.loads(
            "".join(p["text"] for p in item["content"]["parts"] if not p.get("thought"))
        )
    if not isinstance(body, dict) or (
        gem and not {"horizontal", "vertical"}.intersection(body)
    ):
        raise ValueError("root")
    return body


# The app's known annotation vocabulary, including the printed square-bracket
# form used by guest puzzles. Only a recognized trailing marker can follow an
# enumeration; arbitrary trailing prose must not satisfy the length gate.
ANNOTATION = r'(?:מ|כ["״]מ|ח|כ["״]ח|ש|ש["״]כ|ל|ס|ש["״]פ|מש|דו["״]ש|מוש)'
ANNOTATION_SUFFIX = rf'(?:\s*(?:\[\s*{ANNOTATION}\s*\]|\(\s*{ANNOTATION}\s*\)))*\s*[.;]?\s*$'


def enumeration(text, separators=","):
    return re.search(
        rf'\(\s*\d{{1,2}}(?:\s*[{re.escape(separators)}]\s*\d{{1,2}})*\s*\)(?={ANNOTATION_SUFFIX})',
        text,
    )


def validation_text(value):
    # Normalize only an entire, explicitly parenthesized reference; preserve
    # the actual OCR/provider text in the payload and keep JVM link checks.
    match = re.fullmatch(
        r"""\(\s*((?:ראה|ראו|ר\s*['׳״])\s*[:–—-]?\s*["'׳״“”]?\s*\d{1,3}\s*(?:מאוזן|מאונך|אופקי|אנכי|לרוחב|לאורך)\s*["'׳״“”]?[.!?]?)\s*\)""",
        value.strip(),
    )
    return match[1] if match else value


def parse_response(model, expected, body, series="", lines=(), source_order=False):
    return parse_root(model, expected, unpack(model, body), series, lines, source_order)


def parse_root(model, expected, body, series, lines, source_order, partial=False):
    gem = model.startswith("gemini")
    fields = ["horizontal", "vertical"] if gem else ["across", "down"]
    out = {}
    seen = set()
    for d, field in zip("HV", fields, strict=True):
        if gem and "printed_counts" in body:
            count = body["printed_counts"][field]
            if type(count) != int or count != len(expected[d]):
                raise ValueError("printed count")
        entries = body.get(field, [])
        if not isinstance(entries, list):
            raise TypeError("section")
        for row in entries:
            n = row["number"]
            k = d + str(n)
            if type(n) != int or k not in expected[d] or k in seen:
                raise ValueError("key")
            seen.add(k)
            try:
                value = row["text" if gem else "clue"]
                if (
                    not isinstance(value, str)
                    or not re.search("[א-ת]", value)
                    or len(value) > 4000
                ):
                    raise ValueError("text")
                value = re.sub(r"^\s*" + str(n) + r"[.)]\s*", "", value).strip()
                if gem:
                    printed_inline = enumeration(value, ",.;")
                    if printed_inline:
                        a, b = printed_inline.span()
                        value = value[:a] + re.sub("[.;]", ",", printed_inline[0]) + value[b:]
                    verified = spatial(row)
                    if verified:
                        if row.get("length") and parts(row["length"]) != verified:
                            raise ValueError("length conflict")
                        row = dict(row, length=",".join(map(str, verified)))
                inline = enumeration(value)
                numeric = parts(inline.group()) if inline else None
                if row.get("length"):
                    printed = parts(row["length"])
                    if numeric and numeric != printed:
                        raise ValueError("conflict")
                    if not numeric:
                        value += " (" + ",".join(map(str, printed)) + ")"
                    numeric = printed
                if row.get("lengthRtl") and parts(row["lengthRtl"])[::-1] != numeric:
                    raise ValueError("rtl")
                if not numeric and not re.search(
                    r"""(?:ראה|ראו|ר[׳'])\s*[:–—-]?\s*["׳״']?\s*\d+""", value
                ):
                    raise ValueError("missing_length")
                if (
                    model == MODELS[0]
                    and series == MAARIV
                    and row.get("length")
                    and len(numeric) > 1
                ):
                    following = min(
                        (int(x[1:]) for x in expected[d] if int(x[1:]) > n),
                        default=None,
                    )
                    # Serialize once for the board, which reverses printed parts by default.
                    split = wrapped(row["length"], lines, n, value, following)
                    if split == source_order:
                        match = enumeration(value)
                        a, b = match.span()
                        value = value[:a] + "(" + ",".join(map(str, numeric[::-1])) + ")" + value[b:]
                out[k] = value
            except (ValueError, KeyError, TypeError):
                if not partial:
                    raise
    if not partial and set(out) != set(expected["H"] + expected["V"]):
        raise ValueError("incomplete")
    return out


def slots(rows):
    lengths = {}
    n = 0

    def white(y, x):
        return 0 <= y < len(rows) and 0 <= x < len(rows[0]) and rows[y][x] == "."

    for y, row in enumerate(rows):
        for x in reversed(range(len(row))):
            starts = {}
            for direction, dy, dx in (("H", 0, -1), ("V", 1, 0)):
                if white(y - dy, x - dx):
                    continue
                size = 0
                while white(y + dy * size, x + dx * size):
                    size += 1
                if size > 1:
                    starts[direction] = size
            if starts:
                n += 1
            for direction, size in starts.items():
                lengths[direction + str(n)] = size
    return lengths


def logical_check(engine, rows, text):
    """Re-evaluate the fresh transcription with the QA app's linked-entry rules."""
    import base64

    from check_drafts import java

    if set(text) != set(slots(rows)):
        raise ValueError("incomplete logical input")
    data = (
        "/".join(rows)
        + " "
        + " ".join(
            k + ":" + base64.b64encode(validation_text(v).encode()).decode() for k, v in text.items()
        )
    )
    (output,) = java(engine, "LogicalCheck", data)
    accepted, refs, groups = output.split("|")
    valid = set(filter(None, accepted.split(",")))
    references = set(filter(None, refs.split(",")))
    if not (valid | references) <= text.keys():
        raise ValueError("unexpected logical key")
    linked = []
    for group in filter(None, groups.split(";")):
        primary, keys, total = group.split(":")
        members = keys.split(",")
        if primary not in members or not set(members) <= text.keys():
            raise ValueError("invalid logical group")
        linked.append({"primary": primary, "members": members, "printed": int(total)})
    return valid, references, linked


def assess(text, rows, engine):
    flags = warnings(text, slots(rows))
    if not engine or set(text) != set(slots(rows)):
        return flags, []
    valid, refs, groups = logical_check(engine, rows, text)
    for k in valid:
        flags.pop(k, None)
    for k in refs - valid:
        flags[k] = "unresolved_reference"
    return flags, groups


def warnings(text, lengths):
    flags = {}
    for k, s in text.items():
        if re.search(r"(?:ראה|ראו|ר[׳']|עם)\s*\d+", s):
            flags[k] = "linked_review"
            continue
        ending = enumeration(s)
        if not ending:
            flags[k] = "missing_length"
        elif sum(map(int, re.findall(r"\d+", ending.group()))) != lengths[k]:
            flags[k] = "length_mismatch"
    return flags


def chain(
    expected,
    page,
    transport,
    lengths,
    series="",
    lines=(),
    source_order=False,
    engine=None,
    rows=None,
    selection=None,
    diagnostics=None,
):
    if selection is not None:
        selection.clear()
    try:
        group = images.pages(page)
    except ValueError:
        return {}, [["sources", "rejected"]]
    attempts = []
    for model in MODELS:
        stage = "transport"
        flags = {}
        try:
            reply = transport(model, request(model, expected, group, series, engine))
            stage = "response_schema"
            body = unpack(model, reply)
            index = images.selected(body, model.startswith("gemini"), len(group))
            evidence = (
                (lines(index) if callable(lines) else lines if not index else ())
                if model == MODELS[0]
                else ()
            )
            primary = model == MODELS[1]
            stage = "clue_parse"
            values = parse_root(
                model, expected, body, series, evidence, source_order, partial=primary
            )
            if primary:
                stage = "partial_validation"
                flags, _ = (
                    assess(values, rows, engine)
                    if engine and rows
                    else (warnings(values, lengths), [])
                )
                # Keep linked groups intact. A missing reference can change
                # which totals are valid, so never split a potential group.
                for k, flag in flags.items():
                    if flag in ("missing_length", "length_mismatch") and not re.search(
                        r"ראה|ראו|מאוזן|מאונך|עם\s*\d", values[k]
                    ):
                        del values[k]
                missing = {d: [k for k in expected[d] if k not in values] for d in "HV"}
                if any(missing.values()):
                    if any(
                        not re.search(r"\([0-9, ]+\)|מאוזן|מאונך", s)
                        for s in values.values()
                    ):
                        raise ValueError("unverified reference")

                    content = images.repair(
                        group[index], expected, values, series, engine
                    )
                    attempts.append([model, "repair"])
                    stage = "repair_transport"
                    extra = transport(model, gemini_request(model, content))
                    stage = "repair_parse"
                    added = parse_response(model, missing, extra, series)
                    if added.keys() & values.keys():
                        raise ValueError("overwrite")
                    values = {**values, **added}
            stage = "final_validation"
            if engine and rows:
                flags, _ = assess(values, rows, engine)
                if flags:
                    raise ValueError("grid or linked length")
            elif (flags := warnings(values, lengths)):
                raise ValueError("grid_length")
        except (
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            OSError,
            AttributeError,
            subprocess.SubprocessError,
            Image.DecompressionBombError,
        ) as exc:
            if diagnostics is not None:
                diagnostics.append({"model": model, "stage": stage,
                                    "error": type(exc).__name__, "flags": dict(flags)})
            attempts.append([model, "rejected"])
            continue
        if selection is not None:
            selection.update(index=index, model=model)
        return values, attempts + [[model, "accepted"]]
    return {}, attempts


DATED = {
    "GUEST_AVISHAI",
    "ISRAEL_HAYOM_BIRMAN",
    "TARTEY_DEKEL",
    "HAFUCH_DEKEL",
    "MAARIV_ODED_ROZEN",
    "LAISHA_DEKEL",
    "YEDIOTH_MONDAY_DEKEL",
    "YEDIOTH_WEDNESDAY_DEKEL",
    "MAKOR_RISHON",
}


def payload(result, text):
    rows = result["grid"]["rows"]
    h, w = len(rows), len(rows[0])
    if not (
        3 <= h <= 40
        and 3 <= w <= 40
        and all(len(row) == w and set(row) <= {".", "#"} for row in rows)
    ):
        raise ValueError("grid")
    expected = keys(rows)
    if not text or set(text) != set(expected["H"] + expected["V"]):
        raise ValueError("incomplete")
    blocked = "".join(rows)
    issue = result["issue"]
    series, number = issue.split(":", 1)
    known = series in DATED and bool(re.fullmatch("[0-9]{8}", number))
    return {
        "schema": 1,
        "parserSchema": 2,
        "rows": h,
        "cols": w,
        "blocked": blocked,
        "gridSignature": hashlib.sha256(f"{h}x{w}:{blocked}".encode()).hexdigest(),
        "issueKey": issue if known else None,
        "title": issue,
        "revision": 1,
        "answers": {},
        "clues": {k[0] + "_" + k[1:]: v for k, v in text.items()},
    }


def process(folder, tessdata, replay, official, engine=None, *, transport=None):
    r = json.loads((folder / "result.json").read_text())
    if r["grid_only"] or r["issue"] in RETIRED_ISSUES:
        return None
    expected = keys(r["grid"]["rows"])
    if (
        r["keys"] != expected
        or exclusive(r["segments"], {}) != r["segments"]
        or not r["segments"].keys() <= set(expected["H"] + expected["V"])
    ):
        raise ValueError("invalid segmentation")
    attempts = []
    text = {}
    selection = {}
    diagnostics = []
    if replay and r["issue"] not in official:
        directory = replay / folder.name
        calls = set()

        def read(model, _request):
            path = directory / (model + (".repair" if model in calls else "") + ".json")
            calls.add(model)
            if not path.exists():
                raise KeyError("no replay")
            return json.loads(path.read_text())

        series = r["issue"].split(":")[0]

        def lines(index):
            path = directory / (
                "page-lines.txt" if not index else f"page-lines-{index + 1}.txt"
            )
            return (
                path.read_text().splitlines()
                if series == MAARIV and path.exists()
                else []
            )

        try:
            if r.get("manual") and (directory / "sources.json").exists():
                raise ValueError("preserve manual reference")
            group = images.bundle(directory, folder, r)
        except (OSError, ValueError, KeyError, TypeError, Image.DecompressionBombError):
            group = []
            attempts = [["sources", "rejected"]]
        if group:
            text, attempts = chain(
                expected,
                group,
                transport if transport is not None else read,
                slots(r["grid"]["rows"]),
                series,
                lines,
                engine=engine,
                selection=selection,
                diagnostics=diagnostics,
                rows=r["grid"]["rows"],
            )
            if selection:
                selection["sha256"] = hashlib.sha256(
                    group[selection["index"]]
                ).hexdigest()
                if selection["index"]:
                    from analyze import analyze

                    try:
                        if not engine:
                            raise ValueError("reference engine required")
                        with tempfile.TemporaryDirectory() as tmp:
                            located = analyze(
                                r["issue"],
                                r["route"],
                                "png",
                                group[selection["index"]],
                                Path(tmp),
                                engine,
                                tessdata,
                                {},
                                reference_rows=r["grid"]["rows"],
                            )
                            selection["segments"] = located["segments"]
                            selection["missing"] = located["missing"]
                            selection["bounds"] = located["grid"]["bounds"]
                    except (
                        ValueError,
                        KeyError,
                        OSError,
                        IndexError,
                        subprocess.SubprocessError,
                    ):
                        attempts.append(["selected_geometry", "rejected"])
                        selection.clear()
                        text = {}
    source = ("provider" if transport is not None else "replay") if text else "tesseract"
    if r["issue"] in official:
        source = "publisher"
        text = {k.replace("_", ""): v for k, v in official[r["issue"]].items()}
    if not text:
        text = local_text(folder, r, tessdata)
    missing = sorted(set(expected["H"] + expected["V"]) - text.keys())
    flags, links = assess(text, r["grid"]["rows"], engine)
    evidence = {}
    if source == "tesseract" and flags:
        evidence = length_ocr.review(folder, r, text, flags, slots(r["grid"]["rows"]))
        if any(item["applied"] for item in evidence.values()):
            flags, links = assess(text, r["grid"]["rows"], engine)
    return {
        **({"selection": selection} if selection else {}),
        **({"length_review": evidence} if evidence else {}),
        "review": True,
        "links": links,
        "warnings": flags,
        "source": source,
        "attempts": attempts,
        **({"rejections": diagnostics} if diagnostics else {}),
        "missing": missing,
        "partial": text if missing else {},
        "issue": r["issue"],
        "hash": r["hash"],
        "candidate": None if missing else payload(r, text),
    }


def run(review, output, tessdata, replay=None, state=None, engine=None):
    from check_drafts import inventory, publisher

    official = {}
    if bool(state) != bool(engine):
        raise ValueError("supply both state and engine")
    if state:
        meta, refs, images = inventory(review, state)
        for issue in meta.keys() & refs.keys():
            try:
                official[issue] = publisher(
                    engine, *meta[issue], refs[issue], images.get(issue)
                )
            except (ValueError, IndexError, KeyError, subprocess.SubprocessError):
                print(issue, "publisher rejected")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    db = sqlite3.connect(output / "drafts.db")
    failed = 0
    try:
        db.execute(
            "CREATE TABLE drafts(input_id TEXT PRIMARY KEY, draft TEXT NOT NULL)"
        )
        for path in sorted(review.glob("*/result.json")):
            try:
                item = process(path.parent, tessdata, replay, official, engine)
                if item is None:
                    continue
                with db:
                    db.execute(
                        "INSERT INTO drafts VALUES(?,?)",
                        (path.parent.name, json.dumps(item, ensure_ascii=False)),
                    )
                print(item["issue"], item["source"], len(item["missing"]), flush=True)
                failed += bool(item["missing"])
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                subprocess.SubprocessError,
            ) as exc:
                print(path.parent.name, "failed", type(exc).__name__, flush=True)
                failed += 1
        return int(bool(failed or not db.total_changes))
    finally:
        db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for opt in ("review", "output", "tessdata", "replay", "state", "engine"):
        p.add_argument(
            "--" + opt, type=Path, required=opt in ("review", "output", "tessdata")
        )
    raise SystemExit(run(**vars(p.parse_args())))
