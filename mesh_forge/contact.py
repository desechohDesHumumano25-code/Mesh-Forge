"""Non-destructive evaluated surface and ground diagnostics. Blender 4.3."""
import math
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

MAX_FRAMES=1201
MAX_TRIANGLES=250000
MAX_OVERLAP_POTENTIAL=5000000

def _positive(x,name,zero=True):
    if not math.isfinite(x) or x<0 or (not zero and x==0):
        raise ValueError(f'{name}: valor inválido')

def _surface(o,deps,scale):
    if o.type!='MESH':raise ValueError('Se requieren objetos MESH')
    ev=o.evaluated_get(deps); m=ev.to_mesh()
    if m is None:raise ValueError(f'{o.name}: sin malla evaluada')
    try:
        m.calc_loop_triangles()
        if len(m.loop_triangles)>MAX_TRIANGLES:raise ValueError(f'{o.name}: supera límite de triángulos del inspector')
        coords=[ev.matrix_world@v.co*scale for v in m.vertices]
        if any(not all(math.isfinite(x) for x in p) for p in coords):raise ValueError(f'{o.name}: coordenadas no finitas')
        tris=[tuple(t.vertices) for t in m.loop_triangles]
        if not tris:raise ValueError(f'{o.name}: sin superficie triangular')
        ids=sorted({i for t in tris for i in t})
        valid=[t for t in tris if (coords[t[1]]-coords[t[0]]).cross(coords[t[2]]-coords[t[0]]).length_squared>0]
        if not valid:raise ValueError(f'{o.name}: no contiene triángulos no degenerados')
        # IDs are evaluated mesh vertex IDs; polygon IDs need not match the base mesh.
        return dict(name=o.name,coords=coords,tris=valid,ids=ids,degenerate=len(tris)-len(valid),lo=[min(coords[i][k] for i in ids) for k in range(3)],hi=[max(coords[i][k] for i in ids) for k in range(3)])
    finally:ev.to_mesh_clear()

def _scope(objects):
    aux={p.custom_shape for a in bpy.context.scene.objects if a.type=='ARMATURE' for p in a.pose.bones if p.custom_shape}
    return [o for o in dict.fromkeys(objects) if o.type=='MESH' and o not in aux]

def _frames(scene,start,end,subsamples):
    if start is None and end is None:return [scene.frame_current+scene.frame_subframe]
    if start is None or end is None or not math.isfinite(start) or not math.isfinite(end) or end<start or not isinstance(subsamples,int) or not 1<=subsamples<=8:raise ValueError('Rango o subdivisiones inválidos')
    n=math.floor((end-start)*subsamples+1e-9)
    if n+2>MAX_FRAMES+1:raise ValueError(f'Rango excede {MAX_FRAMES} muestras; dividir el análisis')
    ts=[start+i/subsamples for i in range(n+1)]
    if end-ts[-1]>1e-8:ts.append(end)
    if len(ts)>MAX_FRAMES:raise ValueError('Demasiadas muestras')
    return ts

def _run(scene,frames,fn):
    old=(scene.frame_current,scene.frame_subframe)
    try:
        rows=[]
        for f in frames:
            i=math.floor(f);scene.frame_set(i,subframe=f-i)
            bpy.context.view_layer.update()
            rows.append(fn(f,bpy.context.evaluated_depsgraph_get()))
        return rows
    finally:
        scene.frame_set(old[0],subframe=old[1]);bpy.context.view_layer.update()

def audit_ground(objects,scene=None,plane_m=0.,tolerance_m=.002,start=None,end=None,subsamples=1):
    """All face-referenced vertices, world Z. Contact is geometric, not a load estimate."""
    scene=scene or bpy.context.scene;scale=scene.unit_settings.scale_length
    _positive(scale,'Escala',False);_positive(tolerance_m,'Tolerancia')
    if not math.isfinite(plane_m):raise ValueError('Plano inválido')
    obs=_scope(objects)
    if not obs:raise ValueError('Seleccionar al menos una malla')
    frames=_frames(scene,start,end,subsamples)
    def each(f,deps):
        result=[]
        for o in obs:
            s=_surface(o,deps,scale); ids=s['ids']; c=s['coords']; low=min(ids,key=lambda i:c[i].z); z=c[low].z-plane_m
            below=[i for i in ids if c[i].z-plane_m < -tolerance_m]
            near=[i for i in ids if abs(c[i].z-plane_m)<=tolerance_m]
            result.append(dict(object=o.name,vertices=len(ids),degenerate_triangles=s['degenerate'],min_height_m=z,max_penetration_m=max(0.,-z),below_tolerance_count=len(below),near_plane_count=len(near),below_evaluated_vertex_ids=below[:100],lowest_point_world_m=list(c[low]),classification='BELOW_TOLERANCE' if below else 'NEAR_PLANE' if near else 'ABOVE_PLANE'))
        return dict(frame=f,objects=result)
    rows=_run(scene,frames,each); flat=[(r['frame'],o) for r in rows for o in r['objects']]; worst=max(flat,key=lambda p:p[1]['max_penetration_m'])
    return dict(schema='mesh-forge/contact/0.4',mode='ground',unit_scale=scale,plane_world_z_m=plane_m,tolerance_m=tolerance_m,frames=rows,summary=dict(samples=len(rows),objects=len(obs),samples_with_below_tolerance=sum(any(o['below_tolerance_count'] for o in r['objects']) for r in rows),worst_penetration_m=worst[1]['max_penetration_m'],worst_frame=worst[0],worst_object=worst[1]['object']),limitations=['Evaluated mesh surface only, at sampled times; no continuous-time guarantee.','No pressure, friction, foot sliding or physical contact inference.','World Z plane; no terrain geometry or instance expansion.'])

def _points(s):
    c=s['coords']; seen=set()
    def once(p):
        k=tuple(p)
        if k not in seen:seen.add(k);return p
    for i in s['ids']:
        p=once(c[i]);
        if p is not None:yield p
    for i,j,k in s['tris']:
        for p0 in ((c[i]+c[j])/2,(c[j]+c[k])/2,(c[k]+c[i])/2,(c[i]+c[j]+c[k])/3):
            p=once(p0)
            if p is not None:yield p

def _nearest(s,tree):
    best=None;n=0
    for p in _points(s):
        loc,norm,idx,d=tree.find_nearest(p)
        if loc is None:continue
        n+=1
        if best is None or d<best['distance_m']:best=dict(distance_m=float(d),source_point_world_m=list(p),target_point_world_m=list(loc),target_bvh_triangle_index=idx)
    if best is None:raise ValueError('No se pudo calcular distancia BVH')
    return dict(samples=n,**best)

def audit_pair(a,b,scene=None,tolerance_m=.002,start=None,end=None,subsamples=1):
    """Unsigned sampled surface distance + BVH overlap. Not a solid containment test."""
    scene=scene or bpy.context.scene;scale=scene.unit_settings.scale_length
    _positive(scale,'Escala',False);_positive(tolerance_m,'Tolerancia')
    if a==b or len(_scope([a,b]))!=2:raise ValueError('Seleccionar exactamente dos mallas distintas (sin controles auxiliares)')
    frames=_frames(scene,start,end,subsamples)
    def each(f,deps):
        x,y=(_surface(o,deps,scale) for o in (a,b))
        # Guard worst-case allocation of triangle pair list. Never silently truncate the test.
        if len(x['tris'])*len(y['tris'])>MAX_OVERLAP_POTENTIAL:raise ValueError('Par demasiado grande para búsqueda de solapes; dividir por piezas')
        tx,ty=(BVHTree.FromPolygons(s['coords'],s['tris'],all_triangles=True,epsilon=0.) for s in (x,y))
        pairs=sorted(tx.overlap(ty)); ab,ba=_nearest(x,ty),_nearest(y,tx)
        upper=min(ab['distance_m'],ba['distance_m']); lower=math.sqrt(sum(max(0.,x['lo'][k]-y['hi'][k],y['lo'][k]-x['hi'][k])**2 for k in range(3)))
        # BVH may miss coplanar touch; nonzero nearest sample is only an upper bound.
        status='BVH_OVERLAP_REVIEW' if pairs else 'SAMPLED_NEAR' if upper<=tolerance_m else 'AABB_SURFACE_GAP' if lower>tolerance_m else 'INCONCLUSIVE'
        return dict(frame=f,classification=status,bvh_overlap_pairs=len(pairs),bvh_triangle_pair_examples=pairs[:100],sampled_surface_distance_upper_m=upper,aabb_distance_lower_m=lower,a_to_b=ab,b_to_a=ba,degenerate_triangles=[x['degenerate'],y['degenerate']])
    rows=_run(scene,frames,each)
    return dict(schema='mesh-forge/contact/0.4',mode='pair',objects=[a.name,b.name],unit_scale=scale,tolerance_m=tolerance_m,frames=rows,summary=dict(samples=len(rows),overlap_samples=sum(r['bvh_overlap_pairs']>0 for r in rows),sampled_near_count=sum(r['classification']=='SAMPLED_NEAR' for r in rows),inconclusive_count=sum(r['classification']=='INCONCLUSIVE' for r in rows),minimum_sampled_distance_m=min(r['sampled_surface_distance_upper_m'] for r in rows)),limitations=['Unsigned distances from vertices, edge midpoints and centroids to the other triangulated surface; upper bound on surface gap, not penetration depth.','BVH overlap may represent intentional intersection or touch; coplanar overlap can be missed.','No inside/outside or solid containment test. Absence of BVH overlaps does not establish no penetration.','Only specified samples, evaluated geometry, no instances or self-intersection test.'])
