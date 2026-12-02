#!/usr/bin/env python3
"""Read-only Dekel pilot: find printed clue text, not the crossword grid.
Reuse the exact Hebrew OCR model. QA-only: no automatic canonical promotion.
"""
import hashlib, importlib.util, json, math, re, statistics, sys, time
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps
import numpy as np

SOURCE_SHA="ac283d5e0a92ad93d51ef72dba3872833306574b9c1274ba26844213d4c7e640"
# Match normalized Hebrew words (no need to publish the original canonical text).
FINALS=str.maketrans("ךםןףץ","כמנפצ")
BIDI=re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
MARKER=re.compile(r"^(?:([1-9][0-9]?)\s*[.:]|[.:]\s*([1-9][0-9]?))$")
ENUM=re.compile(r"^[;:,.]*\(([1-9][0-9]?(?:\s*[,，]\s*[1-9][0-9]?){0,3})\)[;:,.]*$")
def fingerprints(text):
    return tuple(hashlib.sha256(w.encode()).hexdigest()[:12] for w in re.findall("[א-ת]+",text.translate(FINALS)))
def norm(text):return BIDI.sub("",text).strip()
def start(text):
    m=MARKER.fullmatch(norm(text))
    return int(m[1] or m[2]) if m else None
def bare(text):
    m=re.fullmatch("[1-9][0-9]?",norm(text))
    return int(m[0]) if m else None
def length(text):
    m=ENUM.fullmatch(norm(text))
    if not m:return None
    return sum(int(x) for x in re.split("[,，]",m[1]))
def lcs(a,b):
    prev=[0]*(len(b)+1)
    for x in a:
        row=[0]
        for i,y in enumerate(b):
            row.append(prev[i]+1 if x==y else max(row[-1],prev[i+1]))
        prev=row
    return prev[-1]

@dataclass(frozen=True)
class Word:
    text:str
    box:tuple
    conf:float
    @property
    def mid(self):return (self.box[1]+self.box[3])/2
    @property
    def cx(self):return (self.box[0]+self.box[2])/2

def rows_of(words):
    if not words:return []
    typ=statistics.median(w.box[3]-w.box[1] for w in words)
    rows=[]
    for w in sorted(words,key=lambda w:w.mid):
        if rows and abs(w.mid-statistics.mean(v.mid for v in rows[-1]))<=max(2,typ*.52):
            rows[-1].append(w)
        else:rows.append([w])
    return [sorted(row,key=lambda w:-w.cx) for row in rows]

def overlap(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
def geometry(own,other,bounds,physical_rows):
    boxes=[]
    for row in physical_rows:
        part=[w for w in row if w in own]
        if not part:continue
        l=min(w.box[0] for w in part);r=max(w.box[2] for w in part)
        t=min(w.box[1] for w in part);b=max(w.box[3] for w in part)
        box=(max(bounds[0],l-2),max(bounds[1],t-2),min(bounds[2],r+2),min(bounds[3],b+2))
        # Trim padding without clipping any owned token; reject if foreign ink boxes overlap.
        if any(overlap(box,w.box)>0 for w in other):
            box=(l,t,r,b)
        if any(overlap(box,w.box)>0 for w in other):return None
        boxes.append(box)
    # Only the padding of two fragments may collide. Prefer the original
    # geometry when already disjoint (preserve the certified regression).
    if any(overlap(a,b)>0 for i,a in enumerate(boxes) for b in boxes[i+1:]):
        cores=[]
        for row in physical_rows:
            part=[w for w in row if w in own]
            if part:
                cores.append((min(w.box[0] for w in part),min(w.box[1] for w in part),
                              max(w.box[2] for w in part),max(w.box[3] for w in part)))
        # If only padding overlaps, retain all OCR ink without any padding.
        if all(overlap(a,b)==0 for i,a in enumerate(cores) for b in cores[i+1:]):
            boxes=cores
        else:
            # OCR glyph extents on neighbouring lines sometimes overlap.
            # Merge only overlapping fragments belonging to this SAME clue,
            # and only if their enclosing rectangle excludes foreign tokens.
            boxes=list(cores)
            changed=True
            while changed:
                changed=False
                for i,a in enumerate(boxes):
                    for j in range(i+1,len(boxes)):
                        b=boxes[j]
                        if not overlap(a,b):continue
                        combined=(min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3]))
                        if any(overlap(combined,w.box)>0 for w in other):
                            return None
                        boxes[i]=combined
                        boxes.pop(j)
                        changed=True
                        break
                    if changed:break
        if not all(any(b[0]<=w.box[0] and b[1]<=w.box[1] and b[2]>=w.box[2] and b[3]>=w.box[3]
                       for b in boxes) for w in own):
            return None
        if any(overlap(b,w.box)>0 for b in boxes for w in other):return None
        if any(overlap(a,b)>0 for i,a in enumerate(boxes) for b in boxes[i+1:]):return None
        print("SAME_CLUE_FRAGMENT_GEOMETRY_RESOLVED",len(cores),"->",len(boxes))
    return boxes if 1<=len(boxes)<=5 else None

def match_lane(words,expected,bounds):
    """Allow only unique number + terminal enumeration + ordered canonical text match.
    Bare digits require exact text alignment (not an inferred number).
    """
    rows=rows_of(words);ordered=[w for row in rows for w in row]
    candidates={}
    for key,(want_len,want) in expected.items():
        number=int(key.split("_")[1])
        hits=[]
        for i,w in enumerate(ordered):
            marker=start(w.text)
            is_bare=marker is None and bare(w.text)==number
            if marker!=number and not is_bare:continue
            if w.conf<15:continue
            for j in range(i+2,min(len(ordered),i+38)):
                token=ordered[j]
                # Also accept a physical pair of adjacent OCR tokens making one enumeration.
                end=j
                n=length(token.text)
                if n is None and j+1<len(ordered) and abs(token.mid-ordered[j+1].mid)<=max(3,(token.box[3]-token.box[1])*.6):
                    n=length(token.text+ordered[j+1].text)
                    if n is None:n=length(ordered[j+1].text+token.text)
                    if n is not None:end=j+1
                if n is None:continue
                # The first printed enumeration bounds the clue, even if wrong.
                if n!=want_len:break
                body=ordered[i+1:j]
                if any(start(v.text) is not None or bare(v.text) is not None for v in body):break
                actual=tuple(h for v in body for h in fingerprints(v.text))
                common=lcs(want,actual)
                required=len(want) if len(want)<=3 or is_bare else math.ceil(.75*len(want))
                if common<required or not actual or common/len(actual)<.75:break
                # Protect against misassignment of same number in the other direction.
                competitors=[lcs(other,actual)/max(len(other),len(actual),1)
                             for k,(_,other) in expected.items() if k!=key]
                score=common/max(len(want),len(actual),1)
                if competitors and score-max(competitors)<.18:break
                own=ordered[i:end+1]
                boxes=geometry(own,ordered[:i]+ordered[end+1:],bounds,rows)
                if boxes:
                    hits.append((i,end,boxes,round(score,3),not is_bare))
                break
        if len(hits)==1:candidates[key]=hits[0]
    # Strict physical order and no overlapping crops; withhold conflicting pairs.
    bad=set()
    items=sorted(candidates.items(),key=lambda kv:int(kv[0].split("_")[1]))
    for i,(k,a) in enumerate(items):
        for kk,b in items[i+1:]:
            if a[1]>=b[0] or any(overlap(x,y)>0 for x in a[2] for y in b[2]):bad.update((k,kk))
    return {k:{"boxes":a[2],"score":a[3],"printedMarker":a[4]} for k,a in items if k not in bad}

def split_text_columns(page,words,expected):
    """Pilot layout only: discover text column separators from measured ink.
    No grid topology, grid size, crossword cell positions or grid mask used.
    """
    gray=np.asarray(page.convert("L"))
    h,w=gray.shape
    dark=gray<150
    # The physical vertical rule between text columns is part of this series layout.
    # Restrict search to a broad profile zone; require measured rule, never invent it.
    col=dark.mean(axis=0)
    def rule_groups(x0,x1,minimum):
        inds=np.flatnonzero(col[x0:x1]>=minimum)+x0
        return np.split(inds,np.flatnonzero(np.diff(inds)>1)+1) if len(inds) else []
    middle=rule_groups(int(w*.25),int(w*.40),.55)
    middle=[g for g in middle if 1<=len(g)<=max(7,w//100)]
    if not middle:raise ValueError("No measured separator between printed text columns")
    g=max(middle,key=lambda x:max(col[x]))
    divider=int(round(float(np.median(g))))
    # Find the right edge of printed text from its canonical Hebrew token evidence.
    hset={x for key,(_,hs) in expected.items() if key.startswith("H_") for x in hs}
    vset={x for key,(_,hs) in expected.items() if key.startswith("V_") for x in hs}
    hwords=[v for v in words if v.cx>divider and set(fingerprints(v.text))&hset]
    vwords=[v for v in words if v.cx<divider and set(fingerprints(v.text))&vset]
    if len(hwords)<6 or len(vwords)<6:raise ValueError("Insufficient canonical text evidence for both directions")
    # Use the next actual long printed separator right of known across text.
    # This merely limits the text OCR rectangle. It does not reconstruct a grid.
    minright=max(v.box[2] for v in hwords)
    right_groups=rule_groups(minright,min(w,int(w*.90)),.55)
    right_groups=[x for x in right_groups if 1<=len(x)<=max(7,w//100)]
    if right_groups:
        right=int(right_groups[0][0])-1
    else:
        # A false Hebrew OCR token in the illustration can push minright
        # past the separator. Measure a long printed rule independently,
        # and require canonical word evidence on its text side. A broad
        # ink band is allowed here: its leading edge is the separator.
        # This uses only a layout band, never cell/grid reconstruction.
        lo=max(int(g[-1])+round(w*.18),round(w*.54))
        hi=min(w,round(w*.83))
        found=[]
        for threshold in (.55,.48,.40):
            for band in rule_groups(lo,hi,threshold):
                x=int(band[0])
                inside=[v for v in hwords if v.box[2]<x]
                if len(inside)<6:continue
                # Independently verify a sustained run of dark ink near
                # the leading edge, tolerant of small printing gaps.
                ink=np.flatnonzero(dark[:,max(0,x-1):min(w,x+3)].any(axis=1))
                runs=np.split(ink,np.flatnonzero(np.diff(ink)>4)+1) if len(ink) else []
                longest=max((int(q[-1]-q[0]+1) for q in runs if len(q)),default=0)
                if longest>=h*.50:
                    found.append((x,len(inside),longest,threshold))
            if found:break
        print("TEXT_SEPARATOR_RECOVERY",{"previous_minright":minright,
                                        "measured_candidates":found})
        if found:
            right=min(found,key=lambda q:q[0])[0]-1
        else:
            # Leave the remainder for diagnosis if no separator is proved.
            right=w
    left=int(g[0])-1;across_left=int(g[-1])+2
    if not (left>50 and right-across_left>50):raise ValueError("Invalid text columns")
    print("TEXT_COLUMN_BOUNDS",{"V":[0,0,left,h],"H":[across_left,0,right,h],
                                "across_text_hits":len(hwords),"down_text_hits":len(vwords)})
    return {"V":(0,0,left,h),"H":(across_left,0,right,h)}

def union_area(boxes):
    # Exact integer-pixel rectangle union, including multi-line fragments.
    xs=sorted({x for b in boxes for x in (b[0],b[2])})
    area=0
    for l,r in zip(xs,xs[1:]):
        spans=sorted((b[1],b[3]) for b in boxes if b[0]<r and b[2]>l)
        total=0; end=None
        for t,b in spans:
            if end is None or t>end:
                total+=b-t;end=b
            elif b>end:
                total+=b-end;end=b
        area+=(r-l)*total
    return area

def rect_iou(a,b):
    intersection=[]
    for x in a:
        for y in b:
            z=(max(x[0],y[0]),max(x[1],y[1]),min(x[2],y[2]),min(x[3],y[3]))
            if z[2]>z[0] and z[3]>z[1]:intersection.append(z)
    common=union_area(intersection)
    total=union_area(a)+union_area(b)-common
    return common/total if total else 0.0

def merge_lane_candidates(best,comparisons,expected):
    """Fill gaps using independent OCR passes without replacing a complete
    lane or already selected geometry. Never resolve physical conflicts by
    silently choosing an unrelated candidate. All output is review-only."""
    selected=dict(best)
    keys=sorted(expected,key=lambda key:int(key.split("_")[1]))
    for key in keys:
        if key in selected:continue
        options=comparisons.get(key,[])
        if not options:continue
        # Separate disjoint or substantially different candidates for a
        # repeated number. Require agreement when alternatives disagree.
        ranked=[]
        for order,(tag,item) in enumerate(options):
            support=sum(rect_iou(item["boxes"],v["boxes"])>=.80 for _,v in options)
            ranked.append((support,item["score"],item["printedMarker"],-order,tag,item))
        support,_,_,_,tag,item=max(ranked,key=lambda x:x[:4])
        if support<len(options):
            if support<2 or support*2<=len(options):
                print("MERGE_WITHHELD",key,"ambiguous geometry")
                continue
        number=int(key.split("_")[1])
        # Physical reading order: top-to-bottom, then right-to-left for
        # starts on the same printed row. Distinct clues may share a row.
        def comes_before(a,b):
            x=a["boxes"][0];y=b["boxes"][0]
            if min(x[3],y[3])>max(x[1],y[1]):
                return x[2]>y[2]
            return x[1]<y[1]
        conflict=False
        for other,existing in selected.items():
            if any(overlap(x,y)>0 for x in item["boxes"] for y in existing["boxes"]):
                conflict=True;break
            n=int(other.split("_")[1])
            if not (comes_before(existing,item) if n<number else comes_before(item,existing)):
                conflict=True;break
        if conflict:
            print("MERGE_WITHHELD",key,"physical conflict")
            continue
        selected[key]={**item,"chosenPass":tag}
        print("MERGE_ACCEPTED_FOR_REVIEW",key,tag,"support",support,"of",len(options))
    return selected

def gap_recovery(words,expected,key,selected,bounds,gray=None,tag=""):
    """Review-only recovery when OCR missed the printed marker.
    Require EXACT canonical word sequence + enumeration + immediate
    independently identified neighbours in the same printed lane.
    Never infer a missing clue at a column edge or across another missing clue.
    """
    keys=sorted(expected,key=lambda k:int(k.split("_")[1]))
    i=keys.index(key)
    if i==0 or i==len(keys)-1:return None
    prev,nxt=selected.get(keys[i-1]),selected.get(keys[i+1])
    if not prev or not nxt:return None
    if any(not v["printedMarker"] or v["score"]!=1 for v in (prev,nxt)):return None
    pbox=prev["boxes"][-1];nbox=nxt["boxes"][0]
    used=[b for v in selected.values() for b in v["boxes"]]
    rows=rows_of(words)
    def after(w,b):
        if b[1]<=w.mid<b[3]:return w.box[2]<=b[0]
        return w.mid>=b[3]
    def before(w,b):
        if b[1]<=w.mid<b[3]:return w.box[0]>=b[2]
        return w.mid<b[1]
    own=[w for row in rows for w in row
         if after(w,pbox) and before(w,nbox)
         and not any(overlap(w.box,b)>0 for b in used)]
    wanted_len,wanted=expected[key]
    number=int(key.split("_")[1])
    if len(wanted)<3 or len(own)<3 or len(own)>40:return None
    # Enumeration must terminate the actual gap, with at most two
    # punctuation-only trailing tokens. Permit split OCR enumerations.
    def punct(w):return bool(re.fullmatch(r"[;:,.!?\"'״׳]+",norm(w.text)))
    end=len(own)
    while end>0 and len(own)-end<2 and punct(own[end-1]):end-=1
    enums=[]
    for count in (1,2,3):
        if end<=count:continue
        part=own[end-count:end]
        if max(w.mid for w in part)-min(w.mid for w in part)>max(3,statistics.median(w.box[3]-w.box[1] for w in part)*.6):continue
        n=length("".join(w.text for w in part))
        if n is None:n=length("".join(w.text for w in reversed(part)))
        if n==wanted_len:enums.append(end-count)
    if len(enums)!=1:
        print("GAP_REVIEW",key,tag,"tokens",len(own),"validTerminalEnumerations",len(enums))
        return None
    enum_start=enums[0];body=own[:enum_start]
    # Do not absorb a real marker of any other clue.
    for w in body:
        m=start(w.text) or bare(w.text)
        if m is not None and m!=number:return None
    typ=max(4,statistics.median(w.box[3]-w.box[1] for w in body))
    def prefix_like(w):
        s=norm(w.text)
        d=re.findall(r"[0-9]+",s)
        if d and (len(d)!=1 or int(d[0])!=number):return False
        # Short OCR artefacts representing the number, never a full word.
        return len(re.findall("[א-ת]",s))<=2 and len(s)<=5 and w.box[2]-w.box[0]<=2.5*typ
    matches=[]
    best_lcs=0
    for skip in range(min(2,len(body)-1)+1):
        prefix=body[:skip]
        if not all(prefix_like(w) for w in prefix):continue
        text=body[skip:]
        actual=tuple(h for w in text for h in fingerprints(w.text))
        best_lcs=max(best_lcs,lcs(wanted,actual))
        if actual==wanted:
            if prefix and any(abs(w.mid-text[0].mid)>typ*.65 for w in prefix):continue
            matches.append(skip)
    if not matches:
        print("GAP_REVIEW",key,tag,"tokens",len(own),"matchedWords",best_lcs,"expectedWords",len(wanted),"enumOK",True)
        return None
    # Punctuation-only leading tokens may produce several equivalent
    # matches; all use the SAME complete physical gap, so keep them.
    skip=max(matches)
    # Build rectangles from all tokens, including a misread marker.
    others=[w for w in words if w not in own]
    boxes=geometry(own,others,bounds,rows)
    if not boxes:return None
    # If the number was completely absent from OCR, inspect actual ink
    # immediately to the right of the first text fragment. Extend only
    # within the gap; never invent a marker rectangle.
    first=body[0]
    leading_number=bool(re.match(r"^\W*"+str(number)+r"(?![0-9])",norm(first.text)))
    marker_ink=skip>0 or leading_number
    if not marker_ink and gray is not None:
        l,t,r,b=boxes[0]
        cap=min(bounds[2],r+max(8,round(2.7*typ)))
        if pbox[1] <= (t+b)/2 < pbox[3]:
            cap=min(cap,pbox[0])
        if cap>r:
            strip=gray[t:b,r:cap]<150
            cols=np.flatnonzero(strip.any(axis=0))
            if len(cols) and int(cols[0])<=max(3,round(.8*typ)) and int(cols[-1])<cap-r-1:
                extended=(l,t,min(cap,r+int(cols[-1])+3),b)
                if not any(overlap(extended,z)>0 for z in used) and not any(overlap(extended,w.box)>0 for w in others):
                    boxes[0]=extended
                    marker_ink=True
    if not marker_ink:
        print("GAP_REVIEW",key,tag,"exactTextButMarkerInkUnresolved")
        return None
    if any(overlap(b,z)>0 for b in boxes for z in used):return None
    if any(overlap(a,b)>0 for j,a in enumerate(boxes) for b in boxes[j+1:]):return None
    print("GAP_EXACT_CANDIDATE",key,tag,"markerRecovered",True,"rows",len(boxes))
    return {"boxes":boxes,"score":1,"printedMarker":False,"inferredMarker":True,
            "evidence":"exact-text-enumeration-between-printed-neighbours"}

def recover_unread_markers(passes,expected,selected,bounds,gray,comparisons):
    # OCR passes are distinct preprocessing/segmentation attempts, not
    # independent human verification. Demand consensus and retain REVIEW_ONLY.
    best=dict(selected)
    for key in sorted(set(expected)-set(selected)):
        candidates=[]
        for tag,words in passes:
            item=gap_recovery(words,expected,key,selected,bounds,gray,tag)
            if item:candidates.append(("gap-"+tag,item))
        if len(candidates)<2:continue
        ranked=[]
        for idx,(tag,item) in enumerate(candidates):
            support=sum(rect_iou(item["boxes"],v["boxes"])>=.80 for _,v in candidates)
            ranked.append((support,-idx,tag,item))
        support,_,tag,item=max(ranked,key=lambda x:x[:2])
        if support<2 or support!=len(candidates):
            print("GAP_WITHHELD",key,"ambiguous geometry",support,"of",len(candidates))
            continue
        comparisons[key].extend(candidates)
        best=merge_lane_candidates(best,{key:candidates},expected)
        if key in best:
            print("GAP_RECOVERED_FOR_VISUAL_REVIEW",key,"support",support)
    return best

def review_manifest(page,candidates,comparisons,expected,lanes,source_sha=SOURCE_SHA):
    """Export coordinates and review statistics ONLY. No text or images."""
    w,h=page.size
    grey=np.asarray(page.convert("L"))
    records={}
    for key,chosen in candidates.items():
        boxes=chosen["boxes"]
        direction=key[0]
        bounds=lanes[direction]
        for l,t,r,b in boxes:
            assert bounds[0]<=l<r<=bounds[2] and bounds[1]<=t<b<=bounds[3],key
        assert all(overlap(a,b)==0 for i,a in enumerate(boxes) for b in boxes[i+1:]),key
        agreement=[]
        for tag,proposal in comparisons[key]:
            iou=rect_iou(boxes,proposal["boxes"])
            agreement.append({"pass":tag,"iou":round(iou,3),"score":proposal["score"],"printedMarker":proposal["printedMarker"]})
        # Ink near the rectangle edge is a REVIEW hint, not proof of clipping:
        # glyphs sometimes end at the measured OCR bounding box.
        edge=[]
        for l,t,r,b in boxes:
            tile=grey[t:b,l:r]<135
            edge.append({
                "left":int(tile[:,0].sum()),"right":int(tile[:,-1].sum()),
                "top":int(tile[0,:].sum()),"bottom":int(tile[-1,:].sum())
            })
        records[key]={"boxes":boxes,"score":chosen["score"],"printedMarker":chosen["printedMarker"],
                      "inferredMarker":chosen.get("inferredMarker",False),"evidence":chosen.get("evidence","printed-marker-and-text"),
                      "chosenPass":chosen["chosenPass"],"agreements":agreement,
                      "agreeingPasses":sum(a["iou"]>=.80 for a in agreement),
                      "edgeInk":edge}
    entries=list(records.items())
    for i,(k,a) in enumerate(entries):
        for kk,b in entries[i+1:]:
            assert not any(overlap(x,y)>0 for x in a["boxes"] for y in b["boxes"]),(k,kk)
    assert set(records)<=set(expected)
    return {"schema":"higi-crop-visual-review-v1","status":"REVIEW_ONLY",
            "sourceSha256":source_sha,"width":w,"height":h,"expected":len(expected),
            "matched":len(records),"lanes":lanes,"crops":records,
            "noOverlaps":True,"canonicalWrites":0}

def read_expected(path):
    out={}
    for line in path.read_text().splitlines():
        if not line.strip():continue
        key,n,hs=line.split()
        if key in out or not re.fullmatch("[HV]_[1-9][0-9]?",key):raise ValueError("Invalid key")
        out[key]=(int(n),tuple(hs.split(",")))
    assert len(out)==16
    return out

def from_result(d,x=0,y=0,sx=1,sy=1):
    words=[]
    for v in d["words"]:
        l,t,r,b=v["pixelBox"]
        box=(round(l/sx)+x,round(t/sy)+y,round(r/sx)+x,round(b/sy)+y)
        if box[2]>box[0] and box[3]>box[1]:
            words.append(Word(v["text"],box,v["confidence"]))
    return words

def selftest():
    a,b="שלום עולם טוב","עולם חדש מאד"
    expected={"H_1":(3,fingerprints(a)),"H_2":(5,fingerprints(b))}
    def w(t,x,y):return Word(t,(x,y,x+19,y+13),95)
    words=[w("1.",270,10),w("שלום",245,10),w("עולם",220,10),w("טוב",195,10),w("(3)",170,10),
           w("2.",270,40),w("עולם",245,40),w("חדש",220,40),w("מאד",195,40),w("(5)",170,40)]
    bounds=(0,0,300,90)
    assert len(match_lane(words,expected,bounds))==2
    assert "H_1" not in match_lane(words[1:],expected,bounds)
    bad=words.copy();bad[4]=w("(4)",170,10)
    assert "H_1" not in match_lane(bad,expected,bounds)
    bad=words.copy();bad[1]=w("שגיאה",245,10)
    assert "H_1" not in match_lane(bad,expected,bounds)
    bad=words.copy();bad.extend([w("1.",270,65),w("שלום",245,65),w("עולם",220,65),w("טוב",195,65),w("(3)",170,65)])
    assert "H_1" not in match_lane(bad,expected,bounds)
    # Rectangle-union metric must account for separated printed lines.
    assert rect_iou([(0,0,10,5),(0,10,10,15)],[(0,0,10,5),(0,10,10,15)])==1
    assert rect_iou([(0,0,10,5)],[(5,0,15,5)])==1/3
    assert rect_iou([(0,0,10,5)],[(0,5,10,10)])==0
    # Complementary scans can fill a missing clue, but cannot overwrite
    # selected geometry or introduce an overlapping/reversed clue.
    base={"H_1":{"boxes":[(100,10,140,20)],"score":1,"printedMarker":True,"chosenPass":"page"}}
    good={"boxes":[(100,40,140,50)],"score":1,"printedMarker":True}
    bad={"boxes":[(110,12,145,20)],"score":1,"printedMarker":True}
    assert set(merge_lane_candidates(base,{"H_2":[("alternate",good)]},expected))==set(expected)
    assert merge_lane_candidates(base,{"H_2":[("alternate",bad)]},expected)==base
    assert merge_lane_candidates(base,{"H_2":[("one",good),("two",bad)]},expected)==base
    assert merge_lane_candidates(base,{"H_1":[("other",bad)]},expected)==base
    # Two raw OCR rows have touching padding, and must retain both glyphs.
    row1=[Word("א",(10,10,35,20),95)]
    row2=[Word("ב",(10,21,35,31),95)]
    result=geometry(row1+row2,[],bounds,[row1,row2])
    assert result==[(10,10,35,20),(10,21,35,31)],result
    # Actual overlapping glyph boxes: a same-clue union is safe only when
    # it does not capture a neighbouring clue's token.
    row2=[Word("ב",(25,19,55,31),95)]
    assert geometry(row1+row2,[],bounds,[row1,row2])==[(10,10,55,31)]
    assert geometry(row1+row2,[Word("זר",(40,10,49,17),95)],bounds,[row1,row2]) is None
    # Isolated missing marker: only exact whole-gap matching is allowed.
    gap_expected={"H_1":(3,fingerprints("שלום עולם טוב")),
                  "H_2":(4,fingerprints("עולם חדש מאד")),
                  "H_3":(5,fingerprints("מילה נוספת כאן"))}
    adjacent={"H_1":{"boxes":[(100,10,290,25)],"score":1,"printedMarker":True,"chosenPass":"page"},
              "H_3":{"boxes":[(100,75,290,90)],"score":1,"printedMarker":True,"chosenPass":"page"}}
    gap_words=[w("וו.",270,40),w("עולם",245,40),w("חדש",220,40),w("מאד",195,40),w("(4)",170,40)]
    assert gap_recovery(gap_words,gap_expected,"H_2",adjacent,bounds)["inferredMarker"]
    assert gap_recovery(gap_words,gap_expected,"H_2",{"H_1":adjacent["H_1"]},bounds) is None
    assert gap_recovery(gap_words[:-1]+[w("(5)",170,40)],gap_expected,"H_2",adjacent,bounds) is None
    assert gap_recovery(gap_words[:2]+[w("שגיאה",220,40)]+gap_words[3:],gap_expected,"H_2",adjacent,bounds) is None
    assert gap_recovery([w("7.",270,40)]+gap_words[1:],gap_expected,"H_2",adjacent,bounds) is None
    # A marker entirely missing from OCR needs actual unclaimed image ink.
    g=np.full((90,300),255,np.uint8);g[44:50,271:282]=0
    assert gap_recovery(gap_words[1:],gap_expected,"H_2",adjacent,bounds,g)["inferredMarker"]
    assert gap_recovery(gap_words[1:],gap_expected,"H_2",adjacent,bounds,np.full_like(g,255)) is None
    comp={k:[] for k in gap_expected}
    assert len(recover_unread_markers([("one",gap_words)],gap_expected,adjacent,bounds,g,comp))==2
    assert len(recover_unread_markers([("one",gap_words),("two",gap_words)],gap_expected,adjacent,bounds,g,comp))==3
    print("PASS canonical matcher: prior tests and exact gap recovery, neighbour/length/text/foreign marker rejection, observed ink and consensus")

def diagnose_missing(words,expected,key,bounds,tag):
    # Do not log any clue text, source pixels or answers. Record marker and
    # enumeration evidence and word-match counts for an unaccepted clue.
    want_len,want=expected[key]
    number=int(key.split("_")[1])
    ordered=[w for row in rows_of(words) for w in row]
    summaries=[]
    for i,w in enumerate(ordered):
        if start(w.text)!=number and bare(w.text)!=number:continue
        result={"markerBox":list(w.box),"markerConf":round(w.conf,1),
                "punctuated":start(w.text)==number}
        for j in range(i+1,min(i+38,len(ordered))):
            token=ordered[j]
            if start(token.text) is not None or bare(token.text) is not None:
                result["nextMarker"]=start(token.text) or bare(token.text)
                break
            enum=length(token.text)
            if enum is None and j+1<len(ordered) and abs(token.mid-ordered[j+1].mid)<=max(3,(token.box[3]-token.box[1])*.6):
                enum=length(token.text+ordered[j+1].text)
                if enum is None:enum=length(ordered[j+1].text+token.text)
            if enum is not None:
                actual=tuple(h for v in ordered[i+1:j] for h in fingerprints(v.text))
                result.update({"enum":enum,"expectedEnum":want_len,"lcs":lcs(want,actual),
                               "expectedWords":len(want),"ocrWords":len(actual)})
                break
        summaries.append(result)
    print("MISSING_CLUE_DIAGNOSTIC",key,tag,json.dumps(summaries,separators=(",",":")))

def main(work,probe_path,fixture,source_sha=SOURCE_SHA):
    work,probe_path,fixture=map(Path,(work,probe_path,fixture))
    selftest()
    source=work/"source.jpg"
    assert re.fullmatch(r'[0-9a-f]{64}',source_sha)
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_sha
    expected=read_expected(fixture)
    spec=importlib.util.spec_from_file_location("native_probe",probe_path)
    probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)
    with Image.open(source) as im:page=im.convert("RGB")
    page_words=from_result(json.loads((work/"result.json").read_text()))
    lanes=split_text_columns(page,page_words,expected)
    all_candidates={};comparisons={k:[] for k in expected};start_time=time.monotonic()
    for direction,bounds in lanes.items():
        exp={k:v for k,v in expected.items() if k.startswith(direction+"_")}
        l,t,r,b=bounds
        region=page.crop(bounds)
        passes=[("page",[v for v in page_words if l<=v.box[0] and v.box[2]<=r])]
        best={}
        for tag,psm,scale in [("27-6",6,2.7),("20-6",6,2.0),("35-6",6,3.5),("27-11",11,2.7)]:
            scaled=region.resize((round(region.width*scale),round(region.height*scale)),Image.Resampling.BILINEAR)
            p=work/f"{direction}-{tag}.png";scaled.save(p)
            data=probe.recognize(p,work/"tessdata",work/f"{direction}-{tag}.json",psm,True)
            passes.append((tag,from_result(data,l,t,scaled.width/region.width,scaled.height/region.height)))
        for tag,words in passes:
            candidate=match_lane(words,exp,bounds)
            print("MATCH_PASS",direction,tag,len(candidate),"/",len(exp),"keys",sorted(candidate))
            for key,item in candidate.items():
                comparisons[key].append((tag,item))
            if len(candidate)>len(best):
                best={key:{**item,"chosenPass":tag} for key,item in candidate.items()}
        if len(best)<len(exp):
            best=merge_lane_candidates(best,comparisons,exp)
        if len(best)<len(exp):
            # Extra native OCR is needed only for incomplete lanes. Existing
            # complete lanes and already selected crop positions stay intact.
            gray=ImageOps.autocontrast(region.convert("L"),cutoff=1)
            for tag,psm,scale,mode in [
                ("gray-25-4",4,2.5,"gray"),("gray-30-6",6,3.0,"gray"),
                ("gray-40-11",11,4.0,"gray"),("bw-25-6",6,2.5,"bw"),
                ("gray-15-11",11,1.5,"gray"),("gray-30-3",3,3.0,"gray")]:
                if len(best)==len(exp):break
                scaled=gray.resize((round(region.width*scale),round(region.height*scale)),Image.Resampling.LANCZOS)
                if mode=="bw":scaled=scaled.point(lambda x:0 if x<170 else 255)
                image_file=work/f"{direction}-{tag}.png";scaled.save(image_file)
                try:
                    data=probe.recognize(image_file,work/"tessdata",work/f"{direction}-{tag}.json",psm,True)
                except ValueError:
                    print("ADDITIONAL_PASS_REJECTED",direction,tag)
                    continue
                words=from_result(data,l,t,scaled.width/region.width,scaled.height/region.height)
                passes.append((tag,words))
                candidate=match_lane(words,exp,bounds)
                print("MATCH_ADDITIONAL_PASS",direction,tag,len(candidate),"/",len(exp),"keys",sorted(candidate))
                for key,item in candidate.items():
                    comparisons[key].append((tag,item))
                best=merge_lane_candidates(best,comparisons,exp)
            if len(best)<len(exp):
                best=recover_unread_markers(passes,exp,best,bounds,np.asarray(page.convert("L")),comparisons)
            for key in sorted(set(exp)-set(best)):
                for tag,words in passes:
                    diagnose_missing(words,exp,key,bounds,tag)
        all_candidates.update(best)
    out=review_manifest(page,all_candidates,comparisons,expected,lanes,source_sha)
    (work/"matched.json").write_text(json.dumps(out,indent=2),encoding="utf-8")
    # Public log contains coordinates only, not source bytes, printed text, answers or credentials.
    print("VISUAL_REVIEW_JSON "+json.dumps(out,separators=(",",":"),sort_keys=True),flush=True)
    print("VISUAL_REVIEW_GEOMETRY_PASS",len(out["crops"]),"nonoverlapping bounded crops; visual approval still required")
    print("CANONICAL_TEXT_MATCH_RESULT",len(all_candidates),"/16", "missing",sorted(set(expected)-set(all_candidates)),
          "elapsed_ms",round((time.monotonic()-start_time)*1000),"no grid detection; review only; no cloud writes")
    if len(all_candidates)!=16:raise SystemExit("Incomplete candidate coverage; never publish")
if __name__=="__main__":
    main(*sys.argv[1:])
