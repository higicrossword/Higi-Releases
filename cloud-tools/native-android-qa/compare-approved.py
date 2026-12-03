#!/usr/bin/env python3
"""Strict pixel-level regression gate. No publication, Firebase or image processing."""
import argparse
import copy
import json
import math
import re
from pathlib import Path

REFERENCE = Path(__file__).with_name("approved-reference-20261203.json")

def load_reference(date):
    data = json.loads(REFERENCE.read_text(encoding="utf-8"))
    assert data["status"] == "VISUALLY_APPROVED_REFERENCE_ONLY"
    page = next(p for p in data["pages"] if p["date"] == date)
    validate(page)
    return page

def validate(page):
    w, h = page["width"], page["height"]
    if not (type(w) is int and type(h) is int and 0<w<=20000 and 0<h<=20000):
        raise ValueError("INVALID_IMAGE_DIMENSIONS")
    if not re.fullmatch(r"[a-f0-9]{64}",page["sourceSha256"]):
        raise ValueError("INVALID_SOURCE_SHA")
    crops=page["crops"]
    if not isinstance(crops,dict) or len(crops)!=16:
        raise ValueError("INCOMPLETE_CROPS")
    all_boxes=[]
    for key,boxes in crops.items():
        if not re.fullmatch(r"[HV]_[1-9]\d*",key) or not isinstance(boxes,list) or not 1<=len(boxes)<=30:
            raise ValueError("INVALID_CLUE")
        for box in boxes:
            if len(box)!=4 or any(type(x) is not int for x in box):
                raise ValueError("INVALID_PIXEL_BOX")
            l,t,r,b=box
            if not (0<=l<r<=w and 0<=t<b<=h):
                raise ValueError("OUT_OF_BOUNDS")
            for other,a in all_boxes:
                if other!=key and max(l,a[0])<min(r,a[2]) and max(t,a[1])<min(b,a[3]):
                    raise ValueError("OVERLAPPING_CLUES")
            all_boxes.append((key,box))

def read_report(path):
    page=None
    summary=None
    stages=set()
    for line in path.read_text(encoding="utf-8").splitlines():
        row=line.split("\t")
        if row[0]=="SOURCE" and len(row)==5 and page is None:
            _,date,sha,w,h=row
            page={"date":date,"sourceSha256":sha,"width":int(w),"height":int(h),"crops":{}}
        elif row[0]=="STAGE" and page and len(row)==2:
            stages.add(row[1])
        elif row[0]=="CROP" and page and len(row)==8 and summary is None:
            _,key,status,index,*raw=row
            if status!="TRUSTED":
                raise ValueError("UNTRUSTED_CROP")
            values=[float(x) for x in raw]
            if not all(math.isfinite(x) and 0<=x<=1 for x in values):
                raise ValueError("INVALID_NORMALIZED_COORDINATE")
            boxes=page["crops"].setdefault(key,[])
            if int(index)!=len(boxes):
                raise ValueError("SEGMENT_ORDER_MISMATCH")
            scales=(page["width"],page["height"])*2
            boxes.append([math.floor(x*s+0.5) for x,s in zip(values,scales)])
        elif row[0]=="SUMMARY" and page and len(row)==8 and summary is None:
            summary=row
        else:
            raise ValueError("INCOMPLETE_OR_UNEXPECTED_REPORT")
    if not page or not summary or summary[1]!=page["date"] or summary[2:5]!=["16","16","0"] or int(summary[5])<=0 or int(summary[6])<0 or summary[7]!="true":
        raise ValueError("OCR_INCOMPLETE")
    if not {"IDENTITY_VERIFIED","PHYSICAL_GRID_VERIFIED","ORIGINAL_OCR_RETURNED"} <= stages:
        raise ValueError("MISSING_PROOF")
    validate(page)
    return page

def compare(reference,actual):
    validate(reference)
    validate(actual)
    for field in ("date","sourceSha256","width","height"):
        if reference[field]!=actual[field]:
            raise ValueError("REFERENCE_IDENTITY_MISMATCH")
    if reference["crops"].keys()!=actual["crops"].keys():
        raise ValueError("CLUE_KEYS_MISMATCH")
    changes=[]
    for key,boxes in reference["crops"].items():
        other=actual["crops"][key]
        if boxes!=other:
            if len(boxes)!=len(other):
                changes.append((key,"SEGMENT_COUNT_CHANGED"))
            else:
                delta=max(abs(x-y) for a,b in zip(boxes,other) for x,y in zip(a,b))
                changes.append((key,str(delta)+"px"))
    return changes

def selftest():
    for date in ("20261202","20261104"):
        ref=load_reference(date)
        assert compare(ref,copy.deepcopy(ref))==[]
        changed=copy.deepcopy(ref)
        changed["sourceSha256"]="0"*64
        try:
            compare(ref,changed)
        except ValueError as e:
            assert str(e)=="REFERENCE_IDENTITY_MISMATCH"
        else:
            raise AssertionError("wrong source accepted")
        changed=copy.deepcopy(ref)
        changed["crops"].pop(next(iter(changed["crops"])))
        try:
            compare(ref,changed)
        except ValueError as e:
            assert str(e)=="INCOMPLETE_CROPS"
        else:
            raise AssertionError("missing clue accepted")
        changed=copy.deepcopy(ref)
        key=next(k for k,b in changed["crops"].items() if b[0][2]-b[0][0]>1)
        changed["crops"][key][0][0]+=1
        assert compare(ref,changed)==[(key,"1px")]
        changed=copy.deepcopy(ref)
        changed["crops"][key][0][0]=-1
        try:
            compare(ref,changed)
        except ValueError as e:
            assert str(e)=="OUT_OF_BOUNDS"
        else:
            raise AssertionError("out of bounds accepted")
        changed=copy.deepcopy(ref)
        keys=list(changed["crops"])
        changed["crops"][keys[1]][0]=changed["crops"][keys[0]][0][:]
        try:
            compare(ref,changed)
        except ValueError as e:
            assert str(e)=="OVERLAPPING_CLUES"
        else:
            raise AssertionError("overlap accepted")
    print("QA_APPROVED_COMPARATOR_SELFTEST_OK")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--date")
    p.add_argument("--report",type=Path)
    args=p.parse_args()
    if args.selftest:
        selftest()
        return
    if not args.date or not args.report:
        p.error("--date and --report required")
    changes=compare(load_reference(args.date),read_report(args.report))
    if changes:
        for key,delta in changes:
            print("QA_VISUAL_REFERENCE_CHANGED",args.date,key,delta)
        raise SystemExit("REVIEW_REQUIRED: no automatic acceptance")
    print("QA_APPROVED_REFERENCE_MATCH",args.date,"16/16","EXACT_PIXELS")

if __name__=="__main__":
    main()
