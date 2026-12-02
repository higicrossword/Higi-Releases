#!/usr/bin/env python3
"""Real-page native smoke; independent QA-only grid proof and original Kotlin parser.
No canonical writes, no source or recognized text uploaded. Not a production grid detector.
"""
import base64, importlib.util, json, hashlib, re, statistics, subprocess, sys
from pathlib import Path
from PIL import Image
import numpy as np
from grid_proof import verify_grid_projection, selftest as grid_selftest

MASK="#........##.#.#.#......#....#.#.#.##....#.....#.#.###....#......#.#.#.#.##......."
EXPECTED={"H":{1:8,5:3,6:5,8:4,9:4,11:5,13:3,14:7},
          "V":{1:3,2:5,3:4,4:9,7:6,8:5,10:4,12:3}}
SOURCE_SHA="ac283d5e0a92ad93d51ef72dba3872833306574b9c1274ba26844213d4c7e640"

def verify_grid(a, mask):
    """Require actual long dark grid rules, 10 lines each way, and all 81 cell colors."""
    h,w=a.shape
    groups=[]
    # A candidate printed horizontal rule must span most of the grid, not clue text.
    for y in range(h):
        xs=np.flatnonzero(a[y,int(w*.55):]<150)+int(w*.55)
        if not len(xs):continue
        splits=np.split(xs,np.flatnonzero(np.diff(xs)>4)+1)
        runs=[(int(r[0]),int(r[-1])+1) for r in splits if len(r)>0]
        runs=[(l,r) for l,r in runs if int(w*.57)<=l<=int(w*.84) and r-l>=180 and r-l<=min(h+5,int(w*.44))]
        if not runs:continue
        l,r=max(runs,key=lambda t:t[1]-t[0])
        if groups and y-groups[-1][-1][0]<=2:groups[-1].append((y,l,r))
        else:groups.append([(y,l,r)])
    lines=[tuple(round(statistics.median(v)) for v in zip(*g)) for g in groups if g[-1][0]-g[0][0]<=9]
    def dark_h(y,l,r):
        return float(np.any(a[max(0,y-2):min(h,y+3),l:r]<165,axis=0).mean())
    def dark_v(x,t,b):
        return float(np.any(a[t:b,max(0,x-2):min(w,x+3)]<165,axis=1).mean())
    candidates=[]
    for i,(top,_,_) in enumerate(lines):
        for bottom,_,_ in lines[i+1:]:
            if bottom-top<180:continue
            step=(bottom-top)/9
            targets=[top+k*step for k in range(10)]
            selected=[]
            for t in targets:
                nearest=min(lines,key=lambda v:abs(v[0]-t))
                if abs(nearest[0]-t)>max(3,step*.10):break
                selected.append(nearest)
            if len(selected)!=10 or len(set(selected))!=10:continue
            l=round(statistics.median(p[1] for p in selected))
            r=round(statistics.median(p[2] for p in selected))-1
            if not .93 <= (r-l)/(bottom-top) <= 1.07:continue
            if any(abs(p[1]-l)>4 or abs(p[2]-1-r)>4 for p in selected):continue
            hs=[dark_h(p[0],l,r+1) for p in selected]
            vs=[]
            for k in range(10):
                x=round(l+(r-l)*k/9)
                vs.append(max(dark_v(xx,top,bottom+1) for xx in range(max(0,x-2),min(w,x+3))))
            if min(hs+vs)<.86:continue
            # Center samples deliberately avoid the printed numbers in cell corners.
            observed=[]
            for row in range(9):
                for col in range(9):
                    cy=round(top+(row+.5)*(bottom-top)/9)
                    cx=round(l+(col+.5)*(r-l)/9)
                    radius=max(2,round(step*.16))
                    fraction=float((a[cy-radius:cy+radius+1,cx-radius:cx+radius+1]<120).mean())
                    observed.append("#" if fraction>=.85 else "." if fraction<=.15 else "?")
            if "".join(observed)!=mask:continue
            candidates.append((sum(hs+vs),l,top,r,bottom))
    if not candidates:raise ValueError("No independently verified 9x9 printed grid matching all 81 canonical cells")
    best=max(candidates)
    if any(max(abs(x-y) for x,y in zip(c[1:],best[1:]))>4 for c in candidates):
        raise ValueError("Ambiguous physical grid")
    return best[1:]

def convert_words(result, dst, x=0,y=0, sx=1,sy=1):
    lines=[]
    for w in result["words"]:
        b=w["pixelBox"]
        box=[round(b[0]/sx)+x,round(b[1]/sy)+y,round(b[2]/sx)+x,round(b[3]/sy)+y]
        if box[2]<=box[0] or box[3]<=box[1]:continue
        lines.append("\t".join([base64.b64encode(w["text"].encode()).decode(),
                     *map(str,box),str(round(w["confidence"]))]))
    dst.write_text("\n".join(lines),encoding="utf-8")

def main(work,jar,probe_path):
    work,jar,probe_path=map(Path,(work,jar,probe_path))
    source=work/"source.jpg"
    assert hashlib.sha256(source.read_bytes()).hexdigest()==SOURCE_SHA
    spec=importlib.util.spec_from_file_location("native_probe",probe_path)
    probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)
    with Image.open(source) as im:
        page=im.convert("RGB")
    grey=page.convert("L")
    grey.save(work/"source-gray.png")
    grid_selftest()
    # The original diagnostic detector remains available for comparison. Do not
    # bypass a failed physical proof with hard-coded grid coordinates.
    try:
        l,t,r,b=verify_grid(np.asarray(grey),MASK)
        print("GRID_ORIGINAL_PROOF_OK")
    except ValueError as e:
        print("GRID_ORIGINAL_PROOF_REJECTED:",str(e))
        try:
            l,t,r,b=verify_grid_projection(np.asarray(grey),MASK)
        except ValueError as e:
            raise SystemExit("NATIVE_DEKEL_QA_GRID_REVIEW: "+str(e))
    print("NATIVE_DEKEL_QA_GRID_MATCH 81/81 bounds",l,t,r,b)
    command=["java","-cp",str(jar),"com.example.hebrewcrossword.NativeDekelQA"]
    lanes=subprocess.run(command+["lanes",str(work/"source-gray.png"),str(l),str(t),str(b)],
                         text=True,capture_output=True,check=True,timeout=30).stdout.splitlines()
    if len(lanes)!=2:
        raise SystemExit("NATIVE_DEKEL_QA_LANES_REVIEW: exact sealed column parser withheld lanes")
    convert_words(json.loads((work/"result.json").read_text()),work/"page.tsv")
    total=0
    for line in lanes:
        direction,*coords=line.split("\t")
        x0,y0,x1,y1=map(int,coords)
        assert direction in EXPECTED and 0<=x0<x1<=page.width and 0<=y0<y1<=page.height
        (work/f"expected-{direction}.tsv").write_text("\n".join(f"{n}\t{k}" for n,k in EXPECTED[direction].items()),encoding="utf-8")
        cropped=page.crop((x0,y0,x1,y1))
        for scale,tag in [(2.7,"27"),(2.0,"20"),(3.5,"35")]:
            scaled=cropped.resize((round(cropped.width*scale),round(cropped.height*scale)),Image.Resampling.BILINEAR)
            p=work/f"{direction}-{tag}.png";scaled.save(p)
            # OCR preprocessing and native version are still QA approximations.
            data=probe.recognize(p,work/"tessdata",work/f"{direction}-{tag}.json",6,True)
            convert_words(data,work/f"{direction}-{tag}.tsv",x0,y0,scaled.width/cropped.width,scaled.height/cropped.height)
        out=work/f"crops-{direction}.tsv"
        result=subprocess.run(command+["parse",str(work/"source-gray.png"),direction,*coords,str(work),str(out)],
                              text=True,capture_output=True,check=True,timeout=30)
        print(result.stdout.strip())
        if out.exists():
            nums=set()
            for row in out.read_text().splitlines():
                d,n,*box=row.split("\t");box=list(map(int,box))
                assert d==direction and int(n) in EXPECTED[direction]
                assert x0<=box[0]<box[2]<=x1 and y0<=box[1]<box[3]<=y1
                nums.add(n)
            total+=len(nums)
    print("NATIVE_DEKEL_QA_PROPOSALS",total,"/16; not visually certified; no cloud writes")
    if total!=16: raise SystemExit("Incomplete proposal coverage; do not certify native crops")
if __name__=="__main__":
    main(*sys.argv[1:])
