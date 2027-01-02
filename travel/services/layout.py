"""Places bill photos and paste spaces. Nothing is cropped or stretched: a photo keeps its shape and sits in a card.
Sizes are in mm. Cards fill the width of the page; rows on a page share the height left over."""
from functools import lru_cache
W,GAP=194.0,4.0
CAP=17.0          # label above each card's picture
NEEDW={"tall":44,"port":80,"land":92,"wide":120}
def kind(a): return "tall" if a<.5 else "port" if a<1.05 else "land" if a<2 else "wide"
# Papers that are pasted: the real size in mm, and a little more, so the original always lies inside the box.
PAPER={"small":(90,120),"half":(150,212)}   # "full" gets a sheet of its own, "bigger" only a line
FULLW,FULLH=W-4,268-25-CAP-2                # the biggest picture that fits on a page
SIZES=(.25,.35,.45,.6,.8,1.0)               # plus and minus go through these; None is "automatic"
class It:
    def __init__(s,typ,bill,img=None,px=None,name="",paper="small",part="",size=None):
        s.typ,s.bill,s.img,s.px,s.name,s.paper,s.part,s.size=typ,bill,img,px,name,paper,part,size
        if typ=="photo":
            s.a=px[0]/px[1]; k=kind(s.a); s.k=k
            s.maxw=min(W-4,px[0]/95*25.4)                   # a small photo is not blown up past 95 dots an inch
            if s.a>=.5: s.maxw=min(s.maxw,135*s.a)          # automatic: about half a page at most; plus makes it bigger
            s.needw=min(NEEDW[k],s.maxw); s.needh=s.needw/s.a
            if size is not None:                            # chosen by hand: exactly this size, also when that is a blow-up
                s.maxw=s.needw=max(20,min(FULLW,FULLH*s.a)*SIZES[size]); s.needh=s.needw/s.a
            s.maxh=s.maxw/s.a
            s.blurred=px[0]/(s.maxw/25.4)<75 if size is not None else False
        elif typ=="paste" and paper in PAPER: s.needw,s.needh=PAPER[paper][0]+2,PAPER[paper][1]+2
def flat(items,h=None):
    """One row of cards side by side."""
    if any(i.typ=="none" for i in items): 
        h=24 if items[0].paper=="bigger" else 11
        return dict(h=h,cols=[(W,[(items[0],h)])],cost=0,fixed=True) if len(items)==1 else None
    room=W-GAP*(len(items)-1)
    mins=[max(i.needw+(4 if i.typ=="photo" else 0),44) for i in items]
    if sum(mins)>room+.01: return None
    h=h or max(i.needh+2 for i in items)
    want=[max(m,min(i.maxw,i.a*(h-2))+4) if i.typ=="photo" else m for i,m in zip(items,mins)]
    if sum(want)>room:
        over=sum(want)-room; slack=sum(w-m for w,m in zip(want,mins)); want=[w-over*(w-m)/slack for w,m in zip(want,mins)]
    else:
        ex=room-sum(want); g=[3 if i.typ=="paste" else 1 for i in items]; want=[w+ex*x/sum(g) for w,x in zip(want,g)]
    return dict(h=h+CAP,cols=[(w,[(i,h)]) for i,w in zip(items,want)],cost=sum(waste(i,w,h) for i,w in zip(items,want)),fixed=False)
def waste(i,w,h):
    if i.typ!="photo": return max(0,w*h-i.needw*i.needh*1.6)/4000
    pw=min(w-4,i.a*(h-2),i.maxw); return max(0,w*h-pw*pw/i.a)/2000
def stack(items,w):
    """Cards one under another in a column: the lowest good height, or None."""
    hs=[]
    for i in items:
        if i.typ=="none" or i.needw+(4 if i.typ=="photo" else 0)>w+.01: return None
        hs.append((i.needh+2) if i.typ=="photo" else i.needh)
    return hs
def spread(items,hs,w,H):
    """Shares a column's spare height: photos first, as far as they can grow, then paste spaces."""
    left=H-sum(hs)-CAP*len(hs)-GAP*(len(hs)-1); hs=list(hs)
    for lim in(lambda i:min(i.maxw,w-4)/i.a+2 if i.typ=="photo" else 0, lambda i:1e9 if i.typ=="paste" else 0, lambda i:1e9):
        for _ in range(60):
            g=[k for k,i in enumerate(items) if lim(i)>hs[k]+.5]
            if left<=.05 or not g: break
            d=left/len(g)
            for k in g:
                x=min(d,lim(items[k])-hs[k]); hs[k]+=x; left-=x
    return hs
def stacked(items,H=None):
    """Two columns where at least one holds more than one card, so a tall receipt has small ones beside it."""
    best=None
    for s in range(1,len(items)):
        A,B=items[:s],items[s:]
        for w1 in range(48,int(W-GAP-48)+1,4):
            w=(w1,W-GAP-w1); hs=[stack(c,x) for c,x in zip((A,B),w)]
            if None in hs: continue
            tot=[sum(h)+CAP*len(h)+GAP*(len(h)-1) for h in hs]
            if H and max(tot)>H+.01: continue
            HH=H or max(tot); hh=[spread(c,h,x,HH) for c,h,x in zip((A,B),hs,w)]
            cost=sum(waste(i,x,y) for c,h,x in zip((A,B),hh,w) for i,y in zip(c,h))
            if best is None or HH/40+cost<best[0]: best=(HH/40+cost,dict(h=HH,cols=[(x,list(zip(c,h))) for c,h,x in zip((A,B),hh,w)],cost=cost,fixed=False))
    return best and best[1]
def room(r):
    """How much taller a row can usefully get."""
    if r["fixed"]: return 0
    out=0
    for w,c in r["cols"]:
        for i,h in c:
            if i.typ=="photo": out=max(out,min(i.maxw,W-4 if len(r["cols"])==1 else w*1.15)/i.a+2-h)
            elif all(x.typ=="paste" for _,cc in r["cols"] for x,_ in cc): out=max(out,i.needh+45-h)
    return out
def grow(r,d):
    it=[i for w,c in r["cols"] for i,h in c]
    q=flat(it,r["h"]-CAP+d) if all(len(c)==1 for w,c in r["cols"]) else stacked(it,r["h"]+d)
    return q or r
def pages(items,H,first=0):
    """Fewest pages first, then least empty space, with each bill's cards kept together where they can be."""
    n=len(items); R={}
    for i in range(n):
        for j in range(i+1,min(n,i+5)+1):
            R[i,j]=[r for r in(flat(items[i:j]) if j-i<5 else None,stacked(items[i:j]) if j-i>2 else None) if r and r["h"]<=H]
    @lru_cache(None)
    def best(i,first):
        if i==n: return (0,())
        lim=H-first; out=None
        def go(k,used,cost,rows):
            nonlocal out
            if rows:
                left=max(0,lim-used+GAP-sum(room(R[a,b][q]) for a,b,q in rows)); c=10000+cost+((left/10)**1.5 if k<n else 0)
                if k<n and items[k].bill is items[k-1].bill: c+=25
                rest=best(k,0); t=(c+rest[0],(tuple(rows),)+rest[1])
                if out is None or t[0]<out[0]: out=t
            for j in range(k+1,min(n,k+5)+1):
                for q,r in enumerate(R[k,j]):
                    if used+r["h"]<=lim+.01: go(j,used+r["h"]+GAP,cost+r["cost"],rows+[(k,j,q)])
        go(i,0,0,[])
        return out or (1e15,())
    res=[]
    for pi,p in enumerate(best(0,first)[1]):
        lim=H-(first if pi==0 else 0); rs=[R[a,b][q] for a,b,q in p]
        left=lim-sum(r["h"]+GAP for r in rs)+GAP
        for _ in range(60):
            g=[k for k,r in enumerate(rs) if room(r)>3]
            if not g or left<=1: break
            d=min(4,left/len(g))
            for k in g: rs[k]=grow(rs[k],d)
            left-=d*len(g)
        res.append(rs)
    return res
