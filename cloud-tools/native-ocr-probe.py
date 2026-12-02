#!/usr/bin/env python3
"""Native Linux OCR probe, not the Higi crop engine. No network or Firebase."""
import argparse, csv, hashlib, io, json, math, os, re, subprocess, time, tempfile
from pathlib import Path
from PIL import Image

MODEL_SHA256 = "11f9e43ab227f786352a50f75c94c2e9906f1baba86d93276da19da7ce0904db"
ANDROID_TESS_VERSION = "5.5.1"
MAX_FILE_BYTES = 15_000_000
MAX_PIXELS = 20_000_000

def tsv_words(raw, width, height):
    rows = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "page_num", "block_num", "par_num", "line_num",
                "word_num", "left", "top", "width", "height", "conf", "text"}
    if not required.issubset(rows.fieldnames or []):
        raise ValueError("Invalid TSV schema; expected word-coordinate fields")
    words = []
    for r in rows:
        if r["level"] != "5" or not (r["text"] or "").strip():
            continue
        x, y, w, h = (int(r[k]) for k in ("left", "top", "width", "height"))
        conf = float(r["conf"])
        if not (0 <= x < x + w <= width and 0 <= y < y + h <= height
                and math.isfinite(conf) and 0 <= conf <= 100):
            raise ValueError("Invalid OCR word geometry or confidence")
        words.append({
            "text": r["text"], "confidence": conf,
            "line": [int(r[k]) for k in ("page_num", "block_num", "par_num", "line_num")],
            "pixelBox": [x, y, x+w, y+h],
            "box": [x/width, y/height, (x+w)/width, (y+h)/height],
        })
        if len(words)>10000:
            raise ValueError("Unexpected OCR word count")
    return words

def recognize(source, model_dir, output, psm, permit_nonmatching_version):
    source, model_dir, output = map(Path, (source, model_dir, output))
    if source.resolve() == output.resolve():
        raise ValueError("Cannot overwrite source")
    model = model_dir / "heb.traineddata"
    if hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError("Hebrew model differs from Android")
    if not 0 < source.stat().st_size <= MAX_FILE_BYTES:
        raise ValueError("Source file too large or empty")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(source) as image:
        width, height = image.size
        if image.format not in ("JPEG", "PNG", "WEBP") or width*height > MAX_PIXELS:
            raise ValueError("Unsupported image")
        image.verify()
    version = subprocess.run(["tesseract", "--version"], capture_output=True,
                             text=True, timeout=10, check=True).stdout.splitlines()[0]
    match = re.fullmatch(r"tesseract (\d+\.\d+\.\d+).*", version)
    if not match:
        raise ValueError("Unknown Tesseract version")
    if match.group(1) != ANDROID_TESS_VERSION and not permit_nonmatching_version:
        raise ValueError("Native Tesseract version differs; QA override only")
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    start = time.monotonic()
    # The model directory is intentionally isolated. The named "tsv" config
    # may not exist in that directory; set the renderer explicitly instead.
    with tempfile.TemporaryDirectory(prefix="higi-native-ocr-") as tmp:
        output_base = str(Path(tmp) / "words")
        subprocess.run(
            ["tesseract", str(source.resolve()), output_base, "--tessdata-dir",
             str(model_dir.resolve()), "-l", "heb", "--oem", "1", "--psm",
             str(psm), "-c", "tessedit_create_tsv=1"],
            env=env, capture_output=True, text=True, encoding="utf-8",
            timeout=90, check=True)
        tsv = Path(output_base + ".tsv")
        if not tsv.is_file():
            raise ValueError("Tesseract did not produce a TSV file")
        words = tsv_words(tsv.read_text(encoding="utf-8-sig"), width, height)
    elapsed_ms = round((time.monotonic()-start)*1000)
    result = {
        "status": "OCR_PROBE_ONLY", "cropCertification": False,
        "engine": version, "matchesAndroidEngineVersion": match.group(1)==ANDROID_TESS_VERSION,
        "modelSha256": MODEL_SHA256, "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "width": width, "height": height, "psm": psm, "elapsedMs": elapsed_ms,
        "wordCount": len(words), "lineCount": len({tuple(w["line"]) for w in words}),
        "words": words
    }
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    # Never print the source image, OCR text or coordinates to public CI logs.
    print("OCR_PROBE_SUMMARY "+json.dumps({k:v for k,v in result.items() if k!="words"}))
    if not words:
        raise ValueError("No recognized words")
    return result

if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("model_dir")
    p.add_argument("output")
    p.add_argument("--psm", type=int, choices=(3,4,6,11), default=11)
    p.add_argument("--qa-allow-other-version", action="store_true")
    a=p.parse_args()
    recognize(a.source,a.model_dir,a.output,a.psm,a.qa_allow_other_version)
