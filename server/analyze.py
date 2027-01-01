"""Offline QA on an immutable scan snapshot. No network or Android runtime."""

import argparse
import hashlib
import io
import json
import re
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path
from statistics import median

from PIL import Image, ImageOps

from sources import active_rows


def keys(rows):
    out = {"H": [], "V": []}

    def white(i, j):
        return 0 <= i < len(rows) and 0 <= j < len(rows[i]) and rows[i][j] == "."

    n = 0
    for i, row in enumerate(rows):
        for j in reversed(range(len(row))):
            if not white(i, j):
                continue
            h = not white(i, j + 1) and white(i, j - 1)
            v = not white(i - 1, j) and white(i + 1, j)
            if h or v:
                n += 1
            if h:
                out["H"].append("H" + str(n))
            if v:
                out["V"].append("V" + str(n))
    return out


def bridge(engine, page, *args, data=""):
    return subprocess.run(
        [
            "java",
            "-Xmx450m",
            "-Djava.awt.headless=true",
            "-cp",
            engine,
            "com.example.hebrewcrossword.BridgeKt",
            page,
            *args,
        ],
        input=data,
        text=True,
        capture_output=True,
        timeout=65,
        check=True,
    ).stdout.splitlines()


def detect(engine, page, src, series="", title=""):
    for size in (1400, 800, 1000):
        small = src.copy()
        small.thumbnail((size, size))
        small.convert("RGB").save(page)
        result = bridge(engine, page, series, data=title)
        if not result:
            continue
        head, *rows = result
        if min(len(rows), len(rows[0])) < 7 or min(map(len, keys(rows).values())) < 5:
            continue
        *bounds, score = map(float, head.split())
        scale = (src.width / small.width, src.height / small.height)
        return {
            "rows": rows,
            "bounds": [round(a * b) for a, b in zip(bounds, scale * 2)],
            "confidence": score,
            "scale": size,
        }
    raise ValueError("no_grid")


def load_page(kind, data):
    if kind == "pdf":
        data = subprocess.run(
            ["pdftoppm", "-singlefile", "-scale-to", "1800", "-png", "-"],
            input=data,
            capture_output=True,
            timeout=30,
            check=True,
        ).stdout
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 24000000:
            raise ValueError("oversize")
        return ImageOps.exif_transpose(im).convert("L")


def origin(src, issue, route):
    if src.execute(
        "select 1 from sqlite_master where type='table' and name='origin'"
    ).fetchone():
        return src.execute(
            "select title,thread from origin where issue=? and route=?", (issue, route)
        ).fetchone() or ("", "")
    return "", ""


def inputs(state):
    db = sqlite3.connect(
        (state / "sources.db").resolve().as_uri() + "?mode=ro", uri=True
    )
    try:
        rows = db.execute(
            "select issue,route,kind,hash,data from files join blobs using(hash) where kind not in ('html','json') order by issue,route"
        )
        yield from active_rows(rows)
    finally:
        db.close()


def zones(series, g, w, h, *, guest_extended=False):
    l, t, r, b = g["bounds"]

    def columns(a, y, z, end, mid):
        return {"H": [(mid, y, z, end)], "V": [(a, y, mid, end)]}

    if series.startswith("YEDIOTH_"):
        return columns(0, t - 5, l - 4, h, round(l * 0.49))
    if series == "GALLERY" and r - l < w * 0.65:
        return columns(
            max(0, l - 50),
            b + 4,
            min(w, r + 40),
            min(h, b + round((b - t) * 0.48)),
            (l + r) // 2 - 7,
        )
    if series == "OTHER" and l > w * 0.45:
        return columns(0, t - 6, l - 5, h, l // 2)
    if series == "TARTEY_DEKEL":
        return {
            "H": [(r + 35, round(0.074 * h), w, round(0.703 * h))],
            "V": [
                (r + 35, round(0.703 * h), w, h),
                (r // 2, round(0.72 * h), r + 35, h),
                (0, round(0.72 * h), r // 2, round(0.86 * h)),
            ],
        }
    if series == "HAARETZ_YORAM":
        return {
            "HV": [(l // 2, round(0.06 * h), l - 6, h), (0, round(0.66 * h), l // 2, h)]
        }
    if series == "HAFUCH_DEKEL":
        return {"HV": [(r + 55, t, w, b)]}
    if series in ("ISRAEL_HAYOM_BIRMAN", "LAISHA_DEKEL", "MAARIV_ODED_ROZEN"):
        return {"HV": [(round(w * 0.025), b + 3, w, h)]}
    return columns(
        0,
        b + 4,
        w,
        round((0.94 if guest_extended else 0.85) * h)
        if series == "GUEST_AVISHAI"
        else round(0.887 * h)
        if series == "OTHER"
        else h,
        round(0.51 * w) if series == "GUEST_AVISHAI" else w // 2,
    )


def read_lines(src, rect, tessdata, width=950):
    x, y, r, b = rect
    if not (0 <= x < r <= src.width and 0 <= y < b <= src.height and r - x >= 80):
        raise ValueError("zone")
    scale = min(3, width / (r - x))
    buf = io.BytesIO()
    src.crop(rect).resize(
        (round((r - x) * scale), round((b - y) * scale)), Image.Resampling.LANCZOS
    ).save(buf, "PNG")
    cmd = [
        "tesseract",
        "stdin",
        "stdout",
        "--tessdata-dir",
        tessdata,
        "-l",
        "heb",
        "--psm",
        "6",
        "-c",
        "tessedit_create_tsv=1",
    ]
    raw = subprocess.run(
        cmd, input=buf.getvalue(), capture_output=True, timeout=45, check=True
    ).stdout.decode()
    lines = {}
    for row in raw.splitlines():
        f = row.split("\t", 11)
        if len(f) != 12 or f[0] != "5" or not f[11].strip():
            continue
        a, c, w, h = map(int, f[6:10])
        box = (
            x + round(a / scale),
            y + round(c / scale),
            min(r, x + round((a + w) / scale)),
            min(b, y + round((c + h) / scale)),
        )
        lines.setdefault(tuple(f[1:5]), []).append((f[11], box))
    return normalize(list(lines.values()), rect)


def normalize(lines, rect):
    # Constrain noisy TSV extents to the band around each baseline.
    left, top, right, bottom = rect
    centers = [round(median((b[1] + b[3]) / 2 for _, b in line)) for line in lines]
    result = []
    for i, line in enumerate(lines):
        y = centers[i]
        lo = (centers[i - 1] + y) // 2 if i else top
        hi = (centers[i + 1] + y) // 2 if i + 1 < len(lines) else bottom
        band = []
        for word, (x, t, r, b) in sorted(line, key=lambda p: -p[1][2]):
            if r - x > (right - left) * 0.8 or min(hi, b) <= max(lo, t):
                continue
            if band and r > band[-1][1][0]:
                prev = band[-1][1]
                if x >= prev[0]:
                    continue
                r = prev[0] = (prev[0] + r) // 2
            band.append((word, [x, max(lo, t - 1), r, min(hi, b + 1)]))
        if band:
            result.append(band)
    return result


def split_lines(lines):
    for i, line in enumerate(lines):
        if (
            i
            and any("מאונ" in word or "אנכי" in word for word, _ in line[:2])
            and i >= len(lines) * 0.25
        ):
            return lines[:i], lines[i:]
    if len(lines) < 4:
        return [], []
    cut = max(
        range(len(lines) // 3, 2 * len(lines) // 3 + 1),
        key=lambda i: (
            min(b[1] for _, b in lines[i]) - max(b[3] for _, b in lines[i - 1])
        ),
    )
    return lines[:cut], lines[cut:]


def ocr(src, issue, g, tessdata, width=950, *, guest_extended=False):
    out = {}
    for d, rects in zones(issue.split(":")[0], g, *src.size, guest_extended=guest_extended).items():
        lines = [
            line for rect in rects for line in read_lines(src, rect, tessdata, width)
        ]
        if d == "HV":
            out["H"], out["V"] = split_lines(lines)
        else:
            out[d] = lines
    return out


def quiet_band(src, rect, vertical=False):
    """Find a substantial blank gutter; do not guess through printed content."""
    band = src.crop(rect)
    if vertical:
        band = band.transpose(Image.Transpose.TRANSPOSE)
    offset = rect[0] if vertical else rect[1]
    clear = (
        sum(band.crop((0, y, band.width, y + 1)).histogram()[:180])
        <= band.width * 0.01
        for y in range(band.height)
    )
    gaps = list(runs(clear))
    if not gaps:
        return None
    a, b = max(gaps, key=lambda gap: gap[1] - gap[0])
    if b - a < max(4, round(band.height * 0.08)):
        return None
    return offset + (a + b) // 2


def haaretz_yoram_zones(src, g):
    # The printed left continuation starts under the previous solution grid;
    # its right edge can extend beyond the nominal half-column boundary.
    l = g["bounds"][0]
    w, h = src.size
    if l < 160 or not l < w:
        return None
    top = round(0.06 * h)
    split = quiet_band(src, (round(l * 0.45), top, round(l * 0.58), h), True)
    if split is None:
        return None
    lower = quiet_band(src, (0, round(0.62 * h), split, round(0.72 * h)))
    if lower is None:
        return None
    return [(split, top, l - 6, h), (0, lower, split, h)]


def haaretz_combined_heading(expected, lines):
    # A first clue may be introduced by "5+1 אנכי" instead of "1.".
    # Use the first grid key only when both numbers are expected in this
    # direction and the explicit direction heading precedes the pair.
    # The original pixels and subsequent OCR text remain untouched.
    if not expected or not lines or len(lines[0]) < 3:
        return lines
    first = lines[0]
    heading, marker, direction = [word for word, _ in first[:3]]
    marker = re.sub(r"[\u200e\u200f]", "", marker).strip()
    pair = re.fullmatch(r"(\d{1,2})\+(\d{1,2})[.]?", marker)
    if not (
        heading.rstrip(":") in ("אנכי", "מאונך")
        and direction.rstrip(".:") in ("אנכי", "מאונך")
        and pair
    ):
        return lines
    numbers = {expected[0][0] + n for n in pair.groups()}
    if len(numbers) != 2 or expected[0] not in numbers or not numbers <= set(expected):
        return lines
    return [[first[0], (expected[0][1:] + ".", first[1][1]), *first[2:]], *lines[1:]]


def haaretz_yoram_recovery(src, g, tessdata, width, expected):
    rects = haaretz_yoram_zones(src, g)
    if not rects:
        return {}
    lines = [line for rect in rects for line in read_lines(src, rect, tessdata, width)]
    _, vertical = split_lines(lines)
    return candidates(expected, haaretz_combined_heading(expected, vertical))


def align(expected, words):
    # The Hebrew OCR model often drops the leading digit in aligned lists.
    # Match only unique optima in reading order. A missing boundary invalidates both neighbours.
    best = [(0, frozenset()) for _ in range(len(expected) + 1)]
    for j, (_, word, _) in enumerate(words):
        match = re.fullmatch(r"([0-9]{1,2})([.,]?)", word)
        if not match:
            continue
        num, punct = match.groups()
        prev = best.copy()
        for i, k in enumerate(expected, 1):
            options = [best[i - 1], prev[i]]
            if num == k[1:] or len(num) == 1 and k.endswith(num):
                score = (5 if num == k[1:] else 2) + bool(punct)
                options.append((prev[i - 1][0] + score, prev[i - 1][1] | {(i - 1, j)}))
            high = max(s for s, _ in options)
            best[i] = (
                high,
                frozenset.intersection(*(a for s, a in options if s == high)),
            )
    return dict(best[-1][1])


def runs(values):
    start = None
    for i, on in enumerate([*values, False]):
        if on and start is None:
            start = i
        if not on and start is not None:
            yield start, i
            start = None


def listing(src, rect):
    # Sechel has aligned number gutters. Require the printed dot before
    # every one- or two-digit number, and check the available OCR anchors.
    a, b, _r, _end = rect
    binary = src.crop(rect).point(lambda x: 255 if x < 180 else 0)
    w, h = binary.size
    # Remove long vertical rules before computing text bands.
    for x in range(w):
        if binary.crop((x, 0, x + 1, h)).histogram()[255] > h * 0.6:
            binary.paste(0, (x, 0, x + 1, h))
    bands = []
    for y, z in runs(
        binary.crop((0, t, w, t + 1)).getbbox() is not None for t in range(h)
    ):
        if z - y < 7:
            continue
        row = binary.crop((0, y, w, z))
        x, _, right, _ = row.getbbox()
        if right - x < w * 0.04:
            continue
        components = list(
            runs(
                row.crop((j, 0, j + 1, z - y)).getbbox() is not None
                for j in range(max(0, w - 130), w)
            )
        )
        dots = []
        for u, v in components[-4:-1]:
            if v - u > 5:
                continue
            bounds = row.crop((w - 130 + u, 0, w - 130 + v, z - y)).getbbox()
            if bounds and bounds[3] - bounds[1] <= 5 and bounds[1] > (z - y) * 0.42:
                dots.append(130 - u)
        bands.append((dots, [a + x, b + y, a + right, b + z]))
    return bands


def list_candidates(src, rect, expected, lines):
    bands = listing(src, rect)
    counts = Counter(x for dots, _ in bands for x in dots)
    if len(counts) < 2:
        return {}
    one, two = sorted(x for x, _ in counts.most_common(2))
    if not 6 <= two - one <= 22:
        return {}
    starts = [
        (n, dot)
        for n, (dots, _) in enumerate(bands)
        for dot in dots
        if dot in (one, two)
    ]
    if [dot for n, dot in starts] != [one if len(k) == 2 else two for k in expected]:
        return {}
    words = [(i, w, box) for i, line in enumerate(lines) for w, box in line]
    anchors = align(expected, words)
    if len(anchors) < 0.70 * len(expected):
        return {}
    for i, j in anchors.items():
        _, top, _, bottom = bands[starts[i][0]][1]
        box = words[j][2]
        if not top - 3 <= (box[1] + box[3]) / 2 <= bottom + 3:
            return {}
    starts.append((len(bands), None))
    return {
        k: [box for dots, box in bands[starts[i][0] : starts[i + 1][0]]]
        for i, k in enumerate(expected)
    }


def consistent_digits(expected, words):
    # Only infer repeated final-digit substitutions in an otherwise exact
    # sequence of printed markers. Never replace the original OCR text.
    markers = [
        (i, w[:-1])
        for i, (_, w, _) in enumerate(words)
        if re.fullmatch(r"[0-9]{1,2}\.", w)
    ]
    if len(markers) != len(expected):
        return {}
    errors = []
    for k, (_, n) in zip(expected, markers, strict=True):
        if k[1:-1] != n[:-1]:
            return {}
        if k[-1] != n[-1]:
            errors.append((k[-1], n[-1]))
    if len(set(errors)) != 1 or not 3 <= len(errors) <= len(expected) / 4:
        return {}
    return {i: j for i, (j, _) in enumerate(markers)}


def candidates(expected, lines):
    words = [(i, w, b) for i, line in enumerate(lines) for w, b in line]
    starts = consistent_digits(expected, words) or align(expected, words)
    out = {}
    if len(starts) < len(expected) * 0.55:
        return out
    starts[len(expected)] = len(words)
    for i, k in enumerate(expected):
        if i not in starts or i + 1 not in starts:
            continue
        group = words[starts[i] : starts[i + 1]]
        if not any(re.search("[א-ת]", w) for _, w, _ in group):
            continue
        byline = {}
        for line, w, (l, t, r, b) in group:
            box = byline.setdefault(line, [l, t, r, b])
            box[:] = [min(box[0], l), min(box[1], t), max(box[2], r), max(box[3], b)]
        if len(byline) <= 6:
            out[k] = list(byline.values())
    return out


def exclusive(boxes, manual):
    combined = {**boxes, **manual}
    drop = set()
    for i, (k, a) in enumerate(combined.items()):
        for q, b in list(combined.items())[:i]:
            if any(
                min(x[2], y[2]) > max(x[0], y[0]) and min(x[3], y[3]) > max(x[1], y[1])
                for x in a
                for y in b
            ):
                drop.update({k, q} - manual.keys())
    return {k: v for k, v in combined.items() if k not in drop and v}


def plan(engine, page, issue, g, boxes, manual, src):
    expected = keys(g["rows"])
    valid = expected["H"] + expected["V"]
    for k, segments in manual.items():
        if k not in valid or not segments:
            raise ValueError("bad_manual_key")
        for a, b, c, d in segments:
            if not all(type(x) == int for x in (a, b, c, d)) or not (
                0 <= a < c <= src.width and 0 <= b < d <= src.height
            ):
                raise ValueError("bad_manual_bounds")
    lines = []
    for k in valid:
        for seg in manual.get(k, boxes.get(k)) or [[]]:
            lines.append(" ".join(map(str, [k, int(k in manual), *seg])))
    result = bridge(engine, page, issue, "/".join(g["rows"]), data="\n".join(lines))
    clean = {}
    for row in result:
        k, *coords = row.split()
        box = [round(float(x)) for x in coords]
        if 0 <= box[0] < box[2] <= src.width and 0 <= box[1] < box[3] <= src.height:
            clean.setdefault(k, []).append(box)
    return exclusive(clean, manual)


def analyze(
    issue,
    route,
    kind,
    data,
    dest,
    engine,
    tessdata,
    manual,
    title="",
    reference_rows=None,
):
    src = load_page(kind, data)
    page = dest / "page.png"
    g = detect(engine, page, src, issue.split(":")[0], title)
    if reference_rows is not None:
        if manual or route == "pressreader":
            raise ValueError("locked source")
        # Only borrow the selected page's bounding box, never its numbering.
        g = dict(g, rows=reference_rows)
    src.convert("RGB").save(page)
    expected = keys(g["rows"])
    boxes = {}
    if route != "pressreader":
        for width in (950, 1250, 1050):
            lines = ocr(src, issue, g, tessdata, width)
            for d in expected:
                trial = candidates(expected[d], lines[d])
                if issue.startswith("SECHEL:") and len(trial) < len(expected[d]):
                    rect = zones("SECHEL", g, *src.size)[d][0]
                    trial = list_candidates(src, rect, expected[d], lines[d]) or trial
                if len(trial) > sum(k.startswith(d) for k in boxes):
                    boxes = {
                        k: v for k, v in boxes.items() if not k.startswith(d)
                    } | trial
            if len(boxes) == sum(map(len, expected.values())):
                break
    final = plan(engine, page, issue, g, boxes, manual, src)
    # Only the guest series can retry the lower clue area. Keep the normal
    # result when complete; never drop a previously found key or a manual lock.
    if issue.startswith("GUEST_AVISHAI:") and route != "pressreader":
        for width in (950, 1250, 1050):
            if len(final) == sum(map(len, expected.values())):
                break
            lines = ocr(src, issue, g, tessdata, width, guest_extended=True)
            trial = dict(boxes)
            for d in expected:
                if all(k in final for k in expected[d]):
                    continue
                extended = candidates(expected[d], lines[d])
                prior = {k for k in boxes if k.startswith(d)}
                if prior <= extended.keys() and len(extended) > len(prior):
                    trial = {k: v for k, v in trial.items() if not k.startswith(d)} | extended
            if trial == boxes:
                continue
            proposed = plan(engine, page, issue, g, trial, manual, src)
            if final.keys() < proposed.keys():
                boxes, final = trial, proposed
    # Recover a cut-off continuation and a combined first vertical clue
    # only in this layout. Require complete, exclusive vertical geometry
    # and preserve every existing horizontal crop and manual lock.
    if (
        issue.startswith("HAARETZ_YORAM:")
        and route != "pressreader"
        and any(k not in final for k in expected["V"])
    ):
        for width in (950, 1250, 1050):
            recovered = haaretz_yoram_recovery(src, g, tessdata, width, expected["V"])
            if set(recovered) != set(expected["V"]):
                continue
            trial = {k: v for k, v in boxes.items() if k.startswith("H")} | recovered
            proposed = plan(engine, page, issue, g, trial, manual, src)
            if (
                final.keys() < proposed.keys()
                and set(expected["V"]) <= proposed.keys()
                and all(proposed.get(k) == v for k, v in final.items() if k.startswith("H"))
                and all(proposed.get(k) == v for k, v in manual.items())
            ):
                final = proposed
                break
    for k, segs in final.items():
        for j, box in enumerate(segs):
            src.crop(box).save(dest / f"{k}-{j}.png")
    return {
        "issue": issue,
        "route": route,
        "grid": g,
        "keys": expected,
        "segments": final,
        "manual": list(manual),
        "review": True,
        "grid_only": route == "pressreader",
        "missing": [k for kk in expected.values() for k in kk if k not in final],
    }


def run(state, output, engine, tessdata, locks):
    hints = json.loads(locks.read_text()) if locks else {}
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    failed = 0
    with sqlite3.connect(
        (state / "sources.db").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        titles = {
            (i, r, h): origin(db, i, r)[0]
            for i, r, h in db.execute("select issue,route,hash from files").fetchall()
        }
    db.close()
    for issue, route, kind, digest, data in inputs(state):
        try:
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("digest")
            folder = hashlib.sha256(
                (issue + "|" + route + "|" + digest).encode()
            ).hexdigest()
            dest = output / folder
            dest.mkdir()
            result = analyze(
                issue,
                route,
                kind,
                data,
                dest,
                engine,
                tessdata,
                hints.get(digest, {}),
                titles.get((issue, route, digest), ""),
            )
            result["hash"] = digest
            (dest / "result.json").write_text(json.dumps(result, indent=2))
            print(
                issue,
                route,
                len(result["segments"]),
                len(result["missing"]),
                flush=True,
            )
        except (
            ValueError,
            OSError,
            subprocess.SubprocessError,
            Image.DecompressionBombError,
        ) as exc:
            failed += 1
            print(issue, route, "failed", type(exc).__name__, flush=True)
    return int(failed > 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for opt in ("state", "output", "engine", "tessdata", "locks"):
        p.add_argument("--" + opt, type=Path, required=opt != "locks")
    raise SystemExit(run(**vars(p.parse_args())))
