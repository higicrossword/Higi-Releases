#!/usr/bin/env python3
"""Local isolated Android emulator OCR worker. No HTTP listener or Firebase access.
Only receives a JPEG and canonical metadata from a trusted caller. One job per emulator.
"""
import argparse
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

APP="com.example.hebrewcrossword"
CLASS=APP+".ServerOcrRequestTest"
HERE=Path(__file__).resolve().parent
REMOTE="files/higi-server-ocr"
spec=importlib.util.spec_from_file_location("geometry",HERE/"compare-approved.py")
geometry=importlib.util.module_from_spec(spec)
spec.loader.exec_module(geometry)

def validate_request(req,data):
    if not isinstance(req,dict) or set(req)!={"date","sourceSha256","title","issueKey","blocked"}:
        raise ValueError("INVALID_REQUEST_FIELDS")
    if any(not isinstance(v,str) for v in req.values()):
        raise ValueError("INVALID_REQUEST_TYPES")
    date=req["date"]
    if not re.fullmatch(r"\d{8}",date):
        raise ValueError("INVALID_DATE")
    datetime.datetime.strptime(date,"%Y%m%d")
    if not re.fullmatch(r"YEDIOTH_WEDNESDAY_DEKEL:"+date+r"(?::v:[a-f0-9]{24})?",req["issueKey"]):
        raise ValueError("UNSUPPORTED_SERIES_OR_ISSUE")
    if not 1<=len(req["title"])<=500 or any(ord(c)<32 for c in req["title"]):
        raise ValueError("INVALID_TITLE")
    if not re.fullmatch(r"[#.]{81}",req["blocked"]):
        raise ValueError("INVALID_CANONICAL_GRID")
    if not re.fullmatch(r"[a-f0-9]{64}",req["sourceSha256"]):
        raise ValueError("INVALID_SOURCE_SHA")
    if not 3<=len(data)<=15000000 or not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("INVALID_JPEG")
    if hashlib.sha256(data).hexdigest()!=req["sourceSha256"]:
        raise ValueError("SOURCE_SHA_MISMATCH")

def run_request(req,data,serial):
    validate_request(req,data)
    if not re.fullmatch(r"emulator-\d{4,5}",serial):
        raise ValueError("ISOLATED_EMULATOR_REQUIRED")
    def adb(*args,stdin=None,timeout=30,check=True):
        return subprocess.run(["adb","-s",serial,*args],input=stdin,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              timeout=timeout,check=check).stdout
    # Reject physical devices and require the same offline debug package used in QA.
    lockpath=Path(tempfile.gettempdir())/("higi-ocr-"+str(os.getuid())+"-"+serial+".lock")
    fd=os.open(lockpath,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if adb("shell","getprop","ro.kernel.qemu").strip()!=b"1":
            raise ValueError("ISOLATED_EMULATOR_REQUIRED")
        dump=adb("shell","dumpsys","package",APP).decode(errors="replace")
        if re.search(r"(?m)^\s*android\.permission\.INTERNET(?:\s*:|\s*$)",dump):
            raise ValueError("NETWORK_ENABLED_PACKAGE_REJECTED")
        adb("shell","run-as",APP,"id")
        adb("shell","svc","wifi","disable")
        adb("shell","svc","data","disable")
        def clean():
            adb("shell","am","force-stop",APP+".test",check=False)
            adb("shell","am","force-stop",APP,check=False)
            adb("shell","run-as",APP,"rm","-rf",REMOTE)
        clean()
        try:
            adb("shell","run-as",APP,"mkdir","-p",REMOTE)
            # Explicit constant paths and raw stdin; no request text is interpolated into shell commands.
            for filename,payload in (
                ("request.json",json.dumps(req,ensure_ascii=False).encode("utf-8")),
                ("source.jpg",data)
            ):
                adb("shell","-T","run-as "+APP+" sh -c 'cat > "+REMOTE+"/"+filename+"'",
                    stdin=payload,timeout=30)
            output=adb("shell","am","instrument","-w","-r","-e","class",CLASS,
                       APP+".test/androidx.test.runner.AndroidJUnitRunner",timeout=240)
            text=output.decode("utf-8",errors="replace")
            if not re.search(r"(?m)^OK \(1 test\)\s*$",text) or re.search(r"FAILURES!!!|INSTRUMENTATION_FAILED|INSTRUMENTATION_ABORTED|Process crashed",text):
                raise ValueError("ANDROID_OCR_NOT_FULLY_TRUSTED")
            report=adb("exec-out","run-as",APP,"cat",REMOTE+"/result.tsv")
            if not 1<=len(report)<=65536:
                raise ValueError("INVALID_REPORT_SIZE")
            with tempfile.TemporaryDirectory(prefix="higi-ocr-result-") as tmp:
                f=Path(tmp)/"report.tsv";f.write_bytes(report)
                page=geometry.read_report(f)
            if page["date"]!=req["date"] or page["sourceSha256"]!=req["sourceSha256"]:
                raise ValueError("RESPONSE_IDENTITY_MISMATCH")
            return {"schema":"higi.server-ocr.v1","status":"COMPLETE_REVIEW_ONLY",
                    "issueKey":req["issueKey"],"engine":"LocalOcrCropPass.runForSource",
                    **page}
        finally:
            clean()

def read_limited(path,limit):
    with path.open("rb") as f:
        b=f.read(limit+1)
    if not 1<=len(b)<=limit:
        raise ValueError("INPUT_SIZE_LIMIT")
    return b

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--request",type=Path,required=True)
    p.add_argument("--image",type=Path,required=True)
    p.add_argument("--serial",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    # Do not leave a successful result from a prior request under this output name.
    if a.output.exists():
        raise ValueError("OUTPUT_ALREADY_EXISTS")
    req=json.loads(read_limited(a.request,8192).decode("utf-8"))
    data=read_limited(a.image,15000000)
    result=run_request(req,data,a.serial)
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
        f.write("\n")
    print("QA_DYNAMIC_OCR_COMPLETE",req["date"],len(result["crops"]))

if __name__=="__main__":
    try:
        main()
    except (ValueError,RuntimeError,subprocess.SubprocessError,OSError) as e:
        # Never leak arbitrary paths, subprocess stdout, image text or request values.
        code=str(e) if isinstance(e,ValueError) and re.fullmatch(r"[A-Z0-9_]+",str(e)) else type(e).__name__
        print("QA_DYNAMIC_OCR_FAILED",code,file=sys.stderr)
        sys.exit(1)
