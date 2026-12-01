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

def verify_generated(root, manifest):
    """Validate actual outputs of :app:processDebugGoogleServices, not a presumed layout."""
    root=root.resolve()
    paths=json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(paths,list) or not paths or any(not isinstance(x,str) for x in paths):
        raise RuntimeError("Google Services task did not report its output paths")
    found=[]
    for entry in paths:
        p=pathlib.Path(entry).resolve()
        if not p.is_relative_to(root):
            raise RuntimeError("Google Services task reported an output outside the project")
        print("Google Services declared output:",p.relative_to(root).as_posix())
        if p.is_dir():
            candidates=sorted(p.rglob("*.xml"))
        elif p.is_file() and p.suffix.lower()==".xml":
            candidates=[p]
        else:
            candidates=[]
        for file in candidates:
            resource=ET.parse(file).getroot()
            if resource.tag!="resources":
                continue
            relevant=[(x.attrib.get("name"),x.text) for x in resource
                      if x.tag=="string" and x.attrib.get("name") in ("default_web_client_id","google_app_id")]
            if not relevant:
                continue
            if len(relevant)!=2 or len(dict(relevant))!=2:
                raise RuntimeError("Incomplete or duplicate Google OAuth resources")
            strings=dict(relevant)
            if strings["default_web_client_id"]!=WEB["client_id"] or strings["google_app_id"]!=APP_ID:
                raise RuntimeError("Generated Google OAuth resources do not match Higi Android")
            found.append(file.relative_to(root).as_posix())
    if not found:
        raise RuntimeError("No verified Google OAuth resources in declared task outputs")
    for file in sorted(set(found)):
        print("PASS: generated default_web_client_id and google_app_id match verified Firebase configuration:",file)

def verify_generated_selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d)
        output=root/"app/build/generated/res/processDebugGoogleServices"
        file=output/"values/values.xml"
        file.parent.mkdir(parents=True)
        manifest=root/"outputs.json"
        manifest.write_text(json.dumps([str(output),str(root/"app/build/unused.txt")]),encoding="utf-8")
        resources=ET.Element("resources")
        ET.SubElement(resources,"string",name="default_web_client_id").text=WEB["client_id"]
        ET.SubElement(resources,"string",name="google_app_id").text=APP_ID
        ET.ElementTree(resources).write(file,encoding="utf-8",xml_declaration=True)
        verify_generated(root,manifest)
        resources[0].text="wrong-client"
        ET.ElementTree(resources).write(file,encoding="utf-8",xml_declaration=True)
        try:verify_generated(root,manifest)
        except RuntimeError:pass
        else:raise AssertionError("Accepted incorrect generated OAuth client")
        file.unlink()
        try:verify_generated(root,manifest)
        except RuntimeError:pass
        else:raise AssertionError("Accepted missing generated resources")
        manifest.write_text(json.dumps([str(root.parent)]),encoding="utf-8")
        try:verify_generated(root,manifest)
        except RuntimeError:pass
        else:raise AssertionError("Accepted path outside project")
    print("PASS: actual-output resource verifier tests (alternate layout, wrong value, missing file, outside project)")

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
        verify_generated_selftest()
    elif len(sys.argv)==4 and sys.argv[1]=="--verify-generated":
        verify_generated(pathlib.Path(sys.argv[2]),pathlib.Path(sys.argv[3]))
    else:
        raise SystemExit("Usage: configure_google.py --self-test | --verify-generated PROJECT_ROOT TASK_OUTPUTS_JSON")
