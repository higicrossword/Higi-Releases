"""Private review only. Read physical LTR tuples independently of grid size."""

import itertools
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps


def edge(im):
    mask = im.point(lambda x: 255 if x < 145 else 0)
    ys = [i for i, v in enumerate(mask.getprojection()[1]) if v]
    if not ys:
        return None
    main = max(
        (
            [i for _, i in g]
            for _, g in itertools.groupby(enumerate(ys), lambda p: p[1] - p[0])
        ),
        key=len,
    )
    top = max(0, main[0] - 2)
    bottom = min(im.height, main[-1] + 3)
    h = bottom - top
    xs = [
        i
        for i, v in enumerate(mask.crop((0, top, im.width, bottom)).getprojection()[0])
        if v
    ]
    left = xs[0]
    # Ignore isolated margin dust only, never jump over a word.
    for a, b in itertools.pairwise(xs):
        if a - left >= h / 5:
            break
        if b - a > 2 * h:
            left = b
            break
    return im.crop((left, top, min(xs[-1] + 1, left + 6 * h), bottom))


def consensus(scans):
    readings = []
    for line in scans:
        found = re.match(
            r"^[^a-zA-Z0-9()]{0,4}\(([0-9]{1,2}(?:,[0-9]{1,2})*)\)", line.strip()
        )
        if found:
            readings.append(tuple(map(int, found[1].split(","))))
    if len(readings) >= 2 and len(set(readings)) == 1 and min(readings[0]) > 0:
        return list(readings[0])


def read_edges(files):
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        names = []
        for key, path in files.items():
            with Image.open(path) as im:
                band = edge(im.convert("L"))
            if band is None:
                continue
            names.append(key)
            for h in (48, 68, 88):
                size = (max(1, round(band.width * h / band.height)), h)
                out = Path(tmp) / f"{len(paths)}.png"
                ImageOps.expand(
                    band.resize(size, Image.Resampling.LANCZOS), 20, 255
                ).save(out)
                paths.append(str(out))
        if not paths:
            return {}
        index = Path(tmp) / "list.txt"
        index.write_text("\n".join(paths) + "\n")
        data = (
            subprocess.run(
                ["tesseract", index, "stdout", "-l", "eng", "--psm", "7"],
                capture_output=True,
                check=True,
                timeout=45,
            )
            .stdout.decode()
            .split("\f")
        )
        if len(data) != len(paths):
            return {}
        return {key: consensus(data[3 * i : 3 * i + 3]) for i, key in enumerate(names)}


def review(folder, result, text, flags, sizes):
    files = {
        k: folder / f"{k}-{len(result['segments'][k]) - 1}.png"
        for k, v in flags.items()
        if v in ("missing_length", "length_mismatch")
        and k in result["segments"]
        and k not in (result.get("manual") or {})
    }
    try:
        readings = read_edges(files)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    evidence = {}
    for k, nums in readings.items():
        if not nums or sum(nums) != sizes[k]:
            continue
        original = text[k]
        suffix = re.search(
            r"(?:\(\s*[0-9]{1,2}(?:\s*[,.;]\s*[0-9]{1,2})*\s*\)?|(?<=\s)[0-9]{1,2}\))[.;:!ו \-]*$",
            original,
        )
        item = evidence[k] = {"original": original, "printed": nums, "applied": False}
        if not suffix:
            continue
        prior = list(map(int, re.findall("[0-9]+", suffix[0])))
        if prior != nums and (sum(prior) == sizes[k] or not suffix[0].startswith("(")):
            continue
        prefix = original[: suffix.start()].rstrip()
        if not re.search("[א-ת]", prefix):
            continue
        text[k] = prefix + " (" + ",".join(map(str, nums)) + ")"
        item["applied"] = True
    return evidence
