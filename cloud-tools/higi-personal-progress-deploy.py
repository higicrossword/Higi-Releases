#!/usr/bin/env python3
"""Guarded LIVE RTDB personal progress deployment. Audit is read-only.
Uses existing short-lived WIF identity and the established v205 transport.
Never replaces live rules with a stale repository snapshot.
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent

def load(name,file):
    spec=importlib.util.spec_from_file_location(name,file)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

base=load("existing_rules_transport",HERE/"higi-rtdb-v205-deploy.py")
patcher=load("personal_rules",HERE/"personal-progress/rules.py")

def checked_delta(original,candidate):
    expected=patcher.patch(original)
    if expected!=candidate:
        raise RuntimeError("Candidate differs from the exact additive patch")
    if "userProgress" in original["rules"]:
        raise RuntimeError("userProgress already exists; refuse an unnecessary publication")
    restored=copy.deepcopy(candidate)
    del restored["rules"]["userProgress"]
    if restored!=original:
        raise RuntimeError("An unrelated live rule changed")

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ("prepare","publish"):
        raise SystemExit("Usage: higi-personal-progress-deploy.py prepare|publish")
    token=os.environ.get("FIREBASE_ACCESS_TOKEN","").strip()
    if len(token)<30:raise RuntimeError("Short-lived access token required")
    endpoint=base.rules_url("https://higi-8b169-default-rtdb.europe-west1.firebasedatabase.app")
    folder=Path(os.environ["HIGI_RULES_OUT"])
    if not folder.is_absolute() or folder==Path("/"):raise RuntimeError("Invalid output directory")
    folder.mkdir(parents=True,exist_ok=True)
    original_path=folder/"live-original.json"
    candidate_path=folder/"candidate.json"
    audit_path=folder/"audit.json"
    def save(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if sys.argv[1]=="prepare":
        original,etag=base.get_rules(token,endpoint)
        candidate=patcher.patch(original)
        checked_delta(original,candidate)
        save(original_path,original)
        save(candidate_path,candidate)
        save(audit_path,{"before":base.digest(original),"candidate":base.digest(candidate),"etag":etag})
        print("PASS: live rules read, exactly one additive branch, NOT DEPLOYED")
        print("Live SHA256:",base.digest(original))
        print("Candidate SHA256:",base.digest(candidate))
        print("ETag present:",bool(etag))
        return
    audit=json.loads(audit_path.read_text(encoding="utf-8"))
    original=json.loads(original_path.read_text(encoding="utf-8"))
    candidate=json.loads(candidate_path.read_text(encoding="utf-8"))
    checked_delta(original,candidate)
    if base.digest(original)!=audit["before"] or base.digest(candidate)!=audit["candidate"]:
        raise RuntimeError("Prepared files changed after audit")
    current,tag=base.get_rules(token,endpoint)
    if current!=original or (audit["etag"] and audit["etag"]!=tag):
        raise RuntimeError("Live rules changed; abort before PUT")
    confirmation=os.environ.get("HIGI_PUBLISH_CONFIRM","")
    if tag:
        if confirmation!="PUBLISH-PERSONAL-PROGRESS":
            raise RuntimeError("Explicit conditional publish confirmation required")
    else:
        if audit["etag"] or confirmation!="PUBLISH-NONATOMIC-PERSONAL-PROGRESS":
            raise RuntimeError("No rules ETag: separate non-atomic publish confirmation required")
        latest,latest_tag=base.get_rules(token,endpoint)
        if latest!=original or latest_tag:
            raise RuntimeError("Live rules changed before final check")
    if not (folder/"live-original.json.enc").is_file():
        raise RuntimeError("Encrypted pre-change backup required")
    result=base.put_rules(token,endpoint,candidate,tag)
    actual,_=base.get_rules(token,endpoint)
    if actual!=candidate:raise RuntimeError("Live readback differs; investigate, use saved backup")
    print("PASS: rules published and independently verified; HTTP",result)

if __name__=="__main__":
    main()
