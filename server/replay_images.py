"""Build offline request bodies for prequalified scans of the same issue."""

import base64
import hashlib
import io
import json

from PIL import Image


def pages(value):
    group = list(value) if isinstance(value, (tuple, list)) else [value]
    if not group or any(not isinstance(p, bytes) or not p for p in group[:5]):
        raise ValueError("empty source")
    return group[:5]


def part(raw):
    return {
        "inline_data": {
            "mime_type": "image/png",
            "data": base64.b64encode(raw).decode("ascii"),
        }
    }


def worker_image(raw):
    # Non-image bytes exist only in legacy schema-only unit fixtures.
    if not raw.startswith(b"\x89PNG"):
        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    with Image.open(io.BytesIO(raw)) as im:
        out = io.BytesIO()
        im.convert("RGB").save(out, format="JPEG", quality=92)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode(
            "ascii"
        )


def data_for(numbers):
    return "".join(",".join(map(str, numbers[d])) + "\n" for d in "HV")


def multi(group, numbers, series, engine):
    from check_drafts import java

    parts = []
    for i, raw in enumerate(group, 1):
        parts.extend([{"text": f"תמונה מועמדת {i} מתוך {len(group)}:"}, part(raw)])
    if engine:
        prompt = "\n".join(
            java(
                engine,
                "ExtraPrompt",
                data_for(numbers),
                series,
                "multi",
                str(len(group)),
            )
        )
    else:
        prompt = (
            "Fixture: selected_image, horizontal, vertical, lengths_right_to_left, printed_lengths. "
            + json.dumps(numbers)
        )
    if "selected_image" not in prompt:
        raise ValueError("multi prompt")
    return parts + [{"text": prompt}]


def repair(raw, expected, accepted, series, engine):
    from check_drafts import java

    numbers = {d: sorted(int(k[1:]) for k in expected[d]) for d in "HV"}
    seen = {d: [n for n in numbers[d] if d + str(n) in accepted] for d in "HV"}
    missing = {d: [n for n in numbers[d] if n not in seen[d]] for d in "HV"}
    if sum(map(len, missing.values())) not in (1, 2):
        raise ValueError("repair limit")
    parts = [
        {"text": "תמונה מלאה של המקור; זו אינה רשימת אורכים לאימות מהרשת:"},
        part(raw),
    ]
    if engine:
        with Image.open(io.BytesIO(raw)) as image:
            lines = java(
                engine,
                "ExtraPrompt",
                data_for(numbers) + data_for(seen),
                series,
                "repair",
                str(image.width),
                str(image.height),
            )
            count = int(lines[0])
            if not 0 <= count <= 3:
                raise ValueError("tiles")
            for line in lines[1 : 1 + count]:
                label, *coords = line.split()
                tile = image.crop(tuple(map(int, coords)))
                out = io.BytesIO()
                tile.save(out, format="PNG")
                parts.extend(
                    [
                        {
                            "text": f"הגדלת אזור {label}; חפש את כותרת הכיוון ואת מספר ההגדרה בתמונה עצמה:"
                        },
                        part(out.getvalue()),
                    ]
                )
            prompt = "\n".join(lines[1 + count :])
            if "printed_lengths" not in prompt:
                raise ValueError("repair prompt")
    else:
        prompt = "Fixture: reread only " + json.dumps(missing)
    return parts + [{"text": prompt}]


def selected(body, gem, count):
    n = body.get("selected_image" if gem else "selectedSource", 1)
    if isinstance(n, str) and n.strip().isdecimal():
        n = int(n)
    if type(n) != int:
        n = 1
    return max(0, min(count if gem else min(count, 3), n) - 1)


def bundle(directory, folder, result):
    """Keep reference geometry independent of model choice. Bind each replay
    scan and its optional line evidence to the private reference page."""
    first = (folder / "page.png").read_bytes()
    group = [first]
    manifest = directory / "sources.json"
    if manifest.exists() and not result.get("manual"):
        spec = json.loads(manifest.read_text())
        if spec["issue"] != result["issue"] or spec["hash"] != result["hash"]:
            raise ValueError("wrong source")
        hashes = spec["pages"]
        if (
            not isinstance(hashes, list)
            or not hashes
            or len(hashes) > 5
            or len(set(hashes)) != len(hashes)
        ):
            raise ValueError("page manifest")
        for i, digest in enumerate(hashes, 1):
            raw = first if i == 1 else (directory / f"page-{i}.png").read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("page hash")
            with Image.open(io.BytesIO(raw)) as im:
                if im.format != "PNG" or im.width * im.height > 24000000:
                    raise ValueError("page format")
                im.verify()
            if i > 1:
                group.append(raw)
    return group
