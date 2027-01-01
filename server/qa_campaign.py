"""Private, offline by default. One selected issue per required family."""
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import analyze
import decode
import private_job as job
import sources
from qa_meter import Client, EncryptedClient, Ledger, Stop, wire


def select(records):
    chosen = {}
    for row in sorted(sources.active_rows(records), key=lambda x: (len(x[0]), x[0], x[1])):
        issue, route, kind, _ = row
        family = issue.split(":")[0]
        if family in sources.REQUIRED and route != "pressreader" and kind not in ("html","json"):
            chosen[family] = row
    return chosen


def prepare(db, records, row, root, args, locks):
    issue, route, kind, h = row
    series = issue.split(":")[0]
    folder = root / series
    folder.mkdir()
    evidence = root / "inputs" / series
    evidence.mkdir(parents=True)
    if locks.get(h):
        raise Stop("manual page excluded")
    r = analyze.analyze(issue, route, kind, job.blob(db,h), folder, args.engine,
                        args.tessdata, {}, analyze.origin(db,issue,route)[0])
    r.update(hash=h, page=job.digest((folder/"page.png").read_bytes()))
    (folder/"result.json").write_text(json.dumps(r))
    official = {}
    matching = [x for x in records if x[0] == issue]
    for _, _, fmt, ref in matching:
        if fmt in ("html","json"):
            peer = next((job.blob(db,p) for _,rt,k,p in matching
                         if rt=="pressreader" and k!="json"), None)
            official[issue] = job.publisher(args.engine, fmt, job.blob(db,ref),
                                            r["grid"]["rows"], peer)
    if not official:
        if series in ("SECHEL", "ISRAEL_HAYOM_BIRMAN"):
            raise Stop("publisher evidence missing")
        if args.scans and (args.scans/series/"sources.json").exists():
            src = args.scans/series
            group = decode.images.bundle(src, folder, r)
            if locks and len(group) > 1:
                raise Stop("locked scan")
            (evidence/"sources.json").write_bytes((src/"sources.json").read_bytes())
            for n, page in enumerate(group[1:],2):
                (evidence/f"page-{n}.png").write_bytes(page)
        group = decode.images.bundle(evidence, folder, r)
        if not all(r["keys"].get(d) for d in "HV") or analyze.keys(r["grid"]["rows"]) != r["keys"]:
            raise Stop("grid mismatch")
        decode.logical_check(args.engine,r["grid"]["rows"],
                             {k:"בדיקה (1)" for k in decode.slots(r["grid"]["rows"])})
        if series == decode.MAARIV:
            for n, page in enumerate(group,1):
                lines = subprocess.run(["tesseract","stdin","stdout","--tessdata-dir",
                    str(args.tessdata),"-l","heb","--psm","6"],input=page,
                    check=True,capture_output=True).stdout
                name = "page-lines.txt" if n==1 else f"page-lines-{n}.txt"
                (evidence/name).write_bytes(lines)
        for model in decode.MODELS:
            wire(model, decode.request(model,r["keys"],group,series,args.engine))
    return folder, official


def run(args):
    root = args.private / "qa-two-usd"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077:
        raise Stop("private directory required")
    ledger = Ledger(root/"ledger.sqlite")
    with closing(ledger.db):
        try:
            if args.report:
                return 0
            if not all([args.engine,args.tessdata,args.state]):
                raise Stop("provide --engine --tessdata --state")
            locks = json.loads(args.locks.read_text()) if args.locks else {}
            with tempfile.TemporaryDirectory(dir=root) as tmp, closing(job.source_db(args.state)) as db:
                db.execute("begin")
                records = list(db.execute("select issue,route,kind,hash from files"))
                selected = select(records)
                ready = {}
                for family in sorted(sources.REQUIRED):
                    if family not in selected:
                        print(family, "missing")
                        continue
                    row = selected[family]
                    try:
                        ready[family] = prepare(db,records,row,Path(tmp),args,locks)
                        print(row[0], "publisher" if ready[family][1] else "AI ready")
                    except (ValueError,KeyError,IndexError,TypeError,OSError,
                            subprocess.SubprocessError,Stop) as exc:
                        print(family,"blocked",type(exc).__name__)
                if set(ready) != sources.REQUIRED:
                    return 1
                if getattr(args,"transport_preflight",False):
                    if args.live:
                        raise Stop("transport preflight cannot invoke AI")
                    client = EncryptedClient(ledger,os.environ)
                    health = client.health(require_paid=False)
                    if health.get("paidEnabled") is not False:
                        raise Stop("paid mode must remain disabled")
                    for family,(folder, official) in ready.items():
                        if official:
                            data=(folder/"page.png").read_bytes()
                        else:
                            r=json.loads((folder/"result.json").read_text())
                            group=decode.images.bundle(Path(tmp)/"inputs"/family,folder,r)
                            data=wire(decode.MODELS[0],decode.request(decode.MODELS[0],r["keys"],group,family,args.engine))
                        info=client.secure(data,"probe")
                        if (info.get("paidEnabled") is not False or info.get("bytes")!=len(data) or
                            info.get("sha256")!=hashlib.sha256(data).hexdigest() or
                            info.get("budget")!={"cap":2_000_000_000,"measured":0,"pending":0}):
                            raise Stop("transport verification failed")
                        print(family,"encrypted transport verified",len(data),"bytes",flush=True)
                    return 0
                if not args.live:
                    print("Offline preflight only")
                    return 0
                if os.getenv("HIGI_QA_APPROVAL") != "ALLOW_ONE_USD2_CAMPAIGN":
                    raise Stop("no paid authorization")
                client = EncryptedClient(ledger, os.environ)
                if ledger.report()["calls"]:
                    raise Stop("campaign already started")
                if any(root.glob("*.json")):
                    raise Stop("prior results present")
                client.health()
                # Exclusive, persistent gate even with two simultaneous CLI runs.
                with (root/"started").open("x") as mark:
                    json.dump(selected, mark)
                failed = False
                for family,(folder, official) in ready.items():
                    issue = selected[family][0]
                    def transport(model, body, current=issue):
                        return client.call(current, model, body)
                    draft = decode.process(folder,args.tessdata,Path(tmp)/"inputs",
                                           official,args.engine,transport=transport)
                    with (root/(family+".json")).open("x") as f:
                        json.dump(draft,f,ensure_ascii=False)
                    bad = bool(draft["missing"] or draft["warnings"] or
                               draft["source"]=="tesseract" or draft.get("selection",{}).get("missing"))
                    print(issue,draft["source"],draft["attempts"],"check" if bad else "review")
                    failed |= bad
                return int(failed)
        finally:
            print(json.dumps(ledger.report()))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("private","state","tessdata","engine","locks","scans"):
        parser.add_argument("--"+name,type=Path,required=name=="private")
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--transport-preflight",action="store_true")
    parser.add_argument("--report",action="store_true")
    raise SystemExit(run(parser.parse_args()))
