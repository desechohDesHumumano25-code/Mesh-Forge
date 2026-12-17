"""Virtual exact-position boundary pairing. Never welds or changes data."""
from collections import defaultdict
import math

def inspect(mesh, world, edge_use=None):
    # Reuse topology counts when supplied by core. Only boundary edges need
    # directed face information; storing every face incidence is unnecessary.
    if edge_use is None:
        from collections import Counter
        edge_use=Counter()
        for p in mesh.polygons:
            ids=tuple(p.vertices)
            for a,b in zip(ids,ids[1:]+ids[:1]):
                edge_use[tuple(sorted((a,b)))]+=1
    raw=[]; boundary={}
    for e in mesh.edges:
        key=tuple(sorted(e.vertices))
        if edge_use.get(key,0)==1:
            raw.append(e.index); boundary.setdefault(key,[]).append(e.index)
    if not boundary:
        return dict(raw=[],paired=[],unpaired=[],ambiguous=[])
    buckets=defaultdict(list); unpaired=[]
    for p in mesh.polygons:
        ids=tuple(p.vertices)
        for a,b in zip(ids,ids[1:]+ids[:1]):
            indices=boundary.get(tuple(sorted((a,b))))
            if indices is None: continue
            x,y=tuple(mesh.vertices[a].co),tuple(mesh.vertices[b].co)
            if x==y or not all(math.isfinite(v) for v in x+y):
                unpaired.extend(indices);continue
            buckets[tuple(sorted((x,y)))].extend((idx,x,y,p.index) for idx in indices)
    paired=[]; ambiguous=[]
    for k,edges in buckets.items():
        if len(edges)==2 and edges[0][1]==edges[1][2] and edges[0][2]==edges[1][1]:
            paired.extend(e[0] for e in edges)
        elif len(edges)==1: unpaired.append(edges[0][0])
        else: ambiguous.extend(e[0] for e in edges)
    # Pairing is evidence of coincidence only, not proof of watertightness.
    return dict(raw=raw,paired=sorted(paired),unpaired=sorted(unpaired),ambiguous=sorted(ambiguous))
