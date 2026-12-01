#!/usr/bin/env python3
"""Integrate only verified public OAuth client metadata for Higi Android.

Do not embed the uploaded google-services.json or API keys in Git.
Preserve every unrelated project, client and key field in the pinned build input.
"""
import copy
import json
import pathlib
import sys
import xml.etree.ElementTree as ET

PROJECT="higi-8b169"
NUMBER="568171802572"
PACKAGE="com.example.hebrewcrossword"
APP_ID="1:568171802572:android:efd68d8577f4539f72f769"
SHA1="c9f40fd08139e01093f871672b703ec6d37d403d"
ANDROID={
    "client_id":"568171802572-d1v3fbjclv6r4mchfu7dijmeode5f8bp.apps.googleusercontent.com",
    "client_type":1,
    "android_info":{"package_name":PACKAGE,"certificate_hash":SHA1},
}
WEB={"client_id":"568171802572-ig9gdcgr25jk5gs9b0r6akvspo2sj31a.apps.googleusercontent.com","client_type":3}

def target(doc):
    p=doc.get("project_info",{})
    if p.get("project_id")!=PROJECT or str(p.get("project_number"))!=NUMBER or p.get("firebase_url")!="https://higi-8b169-default-rtdb.europe-west1.firebasedatabase.app":
        raise ValueError("Unexpected Firebase project configuration")
    apps=[c for c in doc["client"] if c.get("client_info",{}).get("android_client_info",{}).get("package_name")==PACKAGE]
    if len(apps)!=1 or apps[0]["client_info"].get("mobilesdk_app_id")!=APP_ID:
        raise ValueError("Higi Android package/app ID is missing or ambiguous")
    return apps[0]

def merge(items,expected):
    if not isinstance(items,list) or any(not isinstance(x,dict) for x in items):
        raise ValueError("Unexpected OAuth list format")
    matches=[]
    for x in items:
        if x.get("client_id")==expected["client_id"]:
            if x!=expected:
                raise ValueError("OAuth client identifier has conflicting metadata")
            matches.append(x)
        elif expected["client_type"]==3 and x.get("client_type")==3:
            raise ValueError("Existing Web OAuth client differs; explicit review required")
        elif expected["client_type"]==1 and x.get("client_type")==1 and x.get("android_info")==expected["android_info"]:
            raise ValueError("Existing Android OAuth client differs; explicit review required")
    if len(matches)>1:
        raise ValueError("Duplicate OAuth client")
    return items if matches else items+[copy.deepcopy(expected)]

def patch(doc):
    new=copy.deepcopy(doc)
    app=target(new)
    app["oauth_client"]=merge(merge(app.get("oauth_client",[]),ANDROID),WEB)
    services=app.setdefault("services",{})
    invite=services.setdefault("appinvite_service",{})
    invite["other_platform_oauth_client"]=merge(invite.get("other_platform_oauth_client",[]),WEB)
    return new

def configure_file(path):
    old=json.loads(path.read_text(encoding="utf-8-sig"))
    new=patch(old)
    if new!=old:
        path.write_text(json.dumps(new,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    assert patch(new)==new
    print("PASS: verified Android and Web OAuth clients configured; unrelated Firebase settings preserved")

def verify_generated(root):
    p=root/"app/build/generated/res/google-services/debug/values/values.xml"
    if not p.is_file():
        raise RuntimeError("Google Services Gradle resource file missing")
    strings={x.attrib.get("name"):x.text for x in ET.parse(p).getroot() if x.tag=="string"}
    if strings.get("default_web_client_id")!=WEB["client_id"] or strings.get("google_app_id")!=APP_ID:
        raise RuntimeError("Generated Google OAuth resources do not match Higi Android")
    print("PASS: generated default_web_client_id and google_app_id match verified Firebase configuration")

def selftest():
    original={"project_info":{"project_id":PROJECT,"project_number":NUMBER,"firebase_url":"https://higi-8b169-default-rtdb.europe-west1.firebasedatabase.app","other":"preserve"},
              "client":[{"client_info":{"mobilesdk_app_id":APP_ID,"android_client_info":{"package_name":PACKAGE}},"api_key":[{"current_key":"fixture-key-not-a-real-key"}],"oauth_client":[],"services":{"another_service":{"value":42},"appinvite_service":{"other_platform_oauth_client":[]}}},
                        {"client_info":{"android_client_info":{"package_name":"com.example.higi.pressreadertester"}},"other":"preserve"}],
              "configuration_version":"1"}
    frozen=copy.deepcopy(original)
    actual=patch(original)
    assert original==frozen
    assert actual["client"][0]["oauth_client"]==[ANDROID,WEB]
    assert actual["client"][0]["services"]["appinvite_service"]["other_platform_oauth_client"]==[WEB]
    assert patch(actual)==actual
    back=copy.deepcopy(actual)
    back["client"][0]["oauth_client"]=[]
    back["client"][0]["services"]["appinvite_service"]["other_platform_oauth_client"]=[]
    assert back==original
    for field,val in [("project_id","another-project"),("project_number","1")]:
        bad=copy.deepcopy(original)
        bad["project_info"][field]=val
        try:patch(bad)
        except ValueError:pass
        else:raise AssertionError("Accepted wrong Firebase project")
    bad=copy.deepcopy(original)
    bad["client"][0]["oauth_client"]=[{"client_id":"different-client","client_type":3}]
    try:patch(bad)
    except ValueError:pass
    else:raise AssertionError("Replaced unrelated Web client")
    print("PASS: configuration merge, idempotency, unrelated-field preservation and fail-closed tests")

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:
        selftest()
    elif len(sys.argv)==3 and sys.argv[1]=="--verify-generated":
        verify_generated(pathlib.Path(sys.argv[2]))
    else:
        raise SystemExit("Usage: configure_google.py --self-test | --verify-generated PROJECT_ROOT")
