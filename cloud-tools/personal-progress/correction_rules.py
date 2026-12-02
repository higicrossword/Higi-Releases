#!/usr/bin/env python3
"""Prepare a narrowly scoped correction rule upgrade. Offline only."""
import copy, json, pathlib, sys
from rules import BRANCH, CELL_WRITE, OWNER
OLD="root.child('userProgress').child($uid).child($puzzleKey).child($revision)"
OLD_CELL=OLD+".child('cells').child($cellId)"
OLD_META=OLD+".child('corrections').child($cellId)"
NEW_CELL="newData.parent().parent().child('cells').child($cellId)"
NEW_META="newData.parent().parent().child('corrections').child($cellId)"
LETTER="/^[אבגדהוזחטיכלמנסעפצקרשת]$/"
SEQ="("+OLD_META+".exists() ? "+OLD_META+".child('seq').val()+1 : 1)"
SCOPE=CELL_WRITE.split(" && newData.isString()")[0]
GUARD=(
    NEW_META+".hasChildren(['seq','from','to'])"
    +" && "+NEW_META+".child('seq').val() === "+SEQ
    +" && "+NEW_META+".child('from').val() === data.val()"
    +" && "+NEW_META+".child('to').val() === newData.val()"
)
NEW_BRANCH=copy.deepcopy(BRANCH)
REV=NEW_BRANCH["$uid"]["$puzzleKey"]["$revision"]
REV["cells"]["$cellId"][".write"]=CELL_WRITE.replace(
    "(!data.exists() || data.val() === newData.val())",
    "(!data.exists() || data.val() === newData.val() || ("+GUARD+"))")
assert REV["cells"]["$cellId"][".write"]!=CELL_WRITE
REV["corrections"]={"$cellId":{
    ".write":SCOPE+" && newData.exists() && "+OLD_CELL+".isString()"
        +" && newData.child('from').val() === "+OLD_CELL+".val()"
        +" && newData.child('to').val() === "+NEW_CELL+".val()"
        +" && newData.child('from').val() !== newData.child('to').val()"
        +" && newData.child('seq').val() === "+SEQ,
    ".validate":"newData.hasChildren(['seq','from','to'])",
    "seq":{".validate":"newData.isNumber() && newData.val() >= 1 && newData.val() <= 1000000000"},
    "from":{".validate":"newData.isString() && newData.val().matches("+LETTER+")"},
    "to":{".validate":"newData.isString() && newData.val().matches("+LETTER+")"},
    "$other":{".validate":False}
}}

def patch(before):
    if before["rules"].get(".read") is not False or before["rules"].get(".write") is not False:
        raise ValueError("Root access must remain closed")
    if before["rules"].get("userProgress")!=BRANCH:
        raise ValueError("Expected exact previously deployed personal-progress rules")
    after=copy.deepcopy(before)
    after["rules"]["userProgress"]=copy.deepcopy(NEW_BRANCH)
    restored=copy.deepcopy(after)
    restored["rules"]["userProgress"]=copy.deepcopy(BRANCH)
    assert restored==before
    print("PASS: unrelated rules unchanged; original scalar cells retained; corrections require paired compare-and-change proof")
    return after
if __name__=="__main__":
    src,dst=map(pathlib.Path,sys.argv[1:])
    if src.resolve()==dst.resolve():raise ValueError("Refuse overwrite")
    dst.write_text(json.dumps(patch(json.loads(src.read_text(encoding="utf-8-sig"))),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
