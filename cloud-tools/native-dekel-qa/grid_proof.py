"""QA-only printed-grid proof. Independent line measurement and exact canonical mask.
Never infer or fabricate a grid solely from canonical data. No production writes.
"""
import numpy as np

def groups(indices,gap=1):
    if not len(indices):
        return []
    return np.split(indices,np.flatnonzero(np.diff(indices)>gap)+1)

def longest_run(a,gap=4):
    inds=np.flatnonzero(a)
    return max((int(x[-1]-x[0]+1) for x in groups(inds,gap)),default=0)

def spread(a,axis,radius=2):
    result=a.copy()
    for d in range(1,radius+1):
        if axis==0:
            result[d:,:]|=a[:-d,:]
            result[:-d,:]|=a[d:,:]
        else:
            result[:,d:]|=a[:,:-d]
            result[:,:-d]|=a[:,d:]
    return result

def band_centers(scores,min_score=.84,max_width=12):
    result=[]
    for g in groups(np.flatnonzero(scores>=min_score)):
        if len(g)>max_width:continue
        best=g[scores[g]>=scores[g].max()-1e-8]
        result.append(int(round(float(np.median(best)))))
    return result

def fit_lines(scores,start,end):
    step=(end-start)/9
    radius=max(2,round(step*.08))
    found=[]
    for k in range(10):
        target=start+k*step
        lo=max(0,round(target)-radius);hi=min(len(scores),round(target)+radius+1)
        if hi<=lo:return None
        ys=np.arange(lo,hi)
        vals=scores[lo:hi]
        # Prefer nearest line among tied full-coverage positions.
        pos=int(min(ys,key=lambda p:(-scores[p],abs(p-target))))
        if scores[pos]<.86:return None
        found.append(pos)
    if any(not .83*step<=b-a<=1.17*step for a,b in zip(found,found[1:])):
        return None
    return found

def read_mask(gray,xs,ys,threshold):
    letters=[]
    for top,bottom in zip(ys,ys[1:]):
        for left,right in zip(xs,xs[1:]):
            # Sample the center, outside printed clue numbers and bars.
            x=round((left+right)/2);y=round((top+bottom)/2)
            dx=max(2,round((right-left)*.15))
            dy=max(2,round((bottom-top)*.15))
            fraction=float((gray[y-dy:y+dy+1,x-dx:x+dx+1]<threshold).mean())
            letters.append("#" if fraction>=.85 else "." if fraction<=.15 else "?")
    return "".join(letters)

def verify_grid_projection(gray,expected,diagnostics=True):
    h,w=gray.shape
    if len(expected)!=81 or not set(expected)<={"#","."}:
        raise ValueError("Invalid canonical 9x9 mask")
    if not (500<=w<=6000 and 240<=h<=6000):
        raise ValueError("Unsupported QA source dimensions")
    start_x=int(w*.53);min_side=max(180,round(h*.36))
    accepted=[];best=None;count=0
    for threshold in (125,165,205):
        dark=gray<threshold
        # Long vertical printed rules are found by actual ink continuity.
        # Adjacent-pixel union handles thin or slightly skewed antialiased rules.
        vv=spread(dark,1,1)
        spans=np.array([longest_run(vv[:,x],5) if x>=start_x else 0 for x in range(w)])
        possible=[]
        for g in groups(np.flatnonzero(spans>=min_side)):
            if len(g)<=12:
                peak=g[spans[g]>=spans[g].max()-2]
                possible.append(int(round(float(np.median(peak)))))
            else:
                # Dense blocks may span several pixels. Use measured edges only.
                possible.extend([int(g[0]),int(g[-1])])
        if diagnostics:
            print("GRID_LONG_VERTICAL_RULES threshold",threshold,"x",possible)
        hh=spread(dark,0,2)
        vv=spread(dark,1,2)
        for i,left in enumerate(possible):
            if not int(w*.55)<=left<=int(w*.85):continue
            for right in possible[i+1:]:
                side=right-left
                if not min_side<=side<=h*1.12:continue
                # Measure horizontal rule coverage within each independently measured x span.
                hs=hh[:,left:right+1].mean(axis=1)
                ys=band_centers(hs)
                for j,top in enumerate(ys):
                    for bottom in ys[j+1:]:
                        height=bottom-top
                        if not .90*side<=height<=1.10*side:continue
                        fy=fit_lines(hs,top,bottom)
                        if fy is None:continue
                        vs=vv[top:bottom+1,:].mean(axis=0)
                        fx=fit_lines(vs,left,right)
                        if fx is None:continue
                        count+=1
                        observed=read_mask(gray,fx,fy,threshold)
                        matches=sum(a==b for a,b in zip(observed,expected))
                        score=float(sum(hs[y] for y in fy)+sum(vs[x] for x in fx))
                        bounds=(fx[0],fy[0],fx[-1],fy[-1])
                        candidate=(matches,score,bounds,threshold,observed)
                        if best is None or candidate[:2]>best[:2]:best=candidate
                        if matches==81:accepted.append(candidate)
    if diagnostics:
        print("GRID_VERIFIED_LINE_CANDIDATES",count,"best_matches",best[0] if best else 0)
        if best:
            print("GRID_BEST_BOUNDS",*best[2],"threshold",best[3],"mask",best[4])
    if not accepted:
        raise ValueError("No measured ten-by-ten grid lines with exact 81-cell mask")
    chosen=max(accepted,key=lambda c:c[1])
    # Do not silently choose between disjoint grids with identical layout.
    if any(max(abs(x-y) for x,y in zip(c[2],chosen[2]))>6 for c in accepted):
        raise ValueError("Ambiguous distinct physical grid candidates")
    return chosen[2]

def selftest():
    mask="#........##.#.#.#......#....#.#.#.##....#.....#.#.###....#......#.#.#.#.##......."
    assert len(mask)==81
    im=np.full((492,1052),255,np.uint8)
    l,t,step=640,36,44
    r,b=l+9*step,t+9*step
    for row in range(9):
        for col in range(9):
            if mask[row*9+col]=="#":
                im[t+row*step:t+(row+1)*step+1,l+col*step:l+(col+1)*step+1]=25
    for k in range(10):
        im[t+k*step:t+k*step+1,l:r+1]=48
        im[t:b+1,l+k*step:l+k*step+1]=48
    got=verify_grid_projection(im,mask,False)
    assert max(abs(x-y) for x,y in zip(got,(l,t,r,b)))<=3,got
    wrong="." + mask[1:]
    for name,test,wanted in (
        ("wrong canonical mask",im,wrong),
        ("blank page",np.full_like(im,255),mask),
        ("one missing printed rule",im.copy(),mask),
    ):
        if name.startswith("one missing"):
            # Remove an entire interior horizontal rule through white/black
            # cells, so a line cannot be accepted from adjacent ink alone.
            y=t+4*step
            test[y-4:y+5,l:r+1]=255
        try:
            verify_grid_projection(test,wanted,False)
        except ValueError:pass
        else:raise AssertionError("Accepted "+name)
    print("PASS projection grid proof: measured grid, exact mask, wrong mask, blank page, missing rule")

if __name__=="__main__":
    selftest()
