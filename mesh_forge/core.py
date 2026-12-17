"""Read-only Blender mesh audit. No mesh operators or file saving."""
import math, collections
from mathutils import Vector
from .proximity import near_previous
from .seams import inspect as inspect_seams


def audit(objects, unit_scale=1.0, distance=1e-5, area=1e-10, weight_tol=1e-4,
          tri_budget=0, ground=False, ground_tol=.002):
    objects=list(objects)
    import bpy
    custom_shapes={p.custom_shape for a in bpy.context.scene.objects if a.type=='ARMATURE' for p in a.pose.bones if p.custom_shape}
    excluded=[o.name for o in objects if o.type=='MESH' and o in custom_shapes]
    meshes=[o for o in objects if o.type=='MESH' and o not in custom_shapes]
    rows=[]; materials=set(); bones=set(); issues=[]; total_surfaces=0
    lo=[math.inf]*3; hi=[-math.inf]*3
    def issue(o, code, severity, count, ids=(), **extra):
        if count: issues.append(dict(object=o.name,code=code,severity=severity,count=count,indices=list(ids)[:100],**extra))
    for o in meshes:
        m=o.data; m.calc_loop_triangles()
        verts=m.vertices; world=[o.matrix_world@v.co*unit_scale for v in verts]
        finite=[i for i,p in enumerate(world) if all(math.isfinite(v) for v in p)]
        issue(o,'NONFINITE_POSITION','error',len(verts)-len(finite))
        for i in finite:
            for k in range(3): lo[k]=min(lo[k],world[i][k]); hi[k]=max(hi[k],world[i][k])
        edge_use=collections.Counter(); used=set(); facekeys=set(); duplicate_faces=[]; deg=[]; small=[]
        for p in m.polygons:
            ids=tuple(p.vertices); used.update(ids)
            for a,b in zip(ids,ids[1:]+ids[:1]): edge_use[tuple(sorted((a,b)))]+=1
            key=tuple(sorted(ids))
            if key in facekeys: duplicate_faces.append(p.index)
            else: facekeys.add(key)
        for t in m.loop_triangles:
            a,b,c=[world[i] for i in t.vertices]
            ar=(b-a).cross(c-a).length*.5
            if not math.isfinite(ar) or ar==0: deg.append(t.index)
            elif ar<=area: small.append(t.index)
        loose=[v.index for v in verts if v.index not in used] # vertices without face, includes wire geometry
        nonman=[]; wire=[]
        for e in m.edges:
            count=edge_use.get(tuple(sorted(e.vertices)),0)
            if count>2: nonman.append(e.index)
            elif count==0: wire.append(e.index)
        near=near_previous(world,finite,distance)
        issue(o,'ZERO_OR_NONFINITE_TRIANGLE','warning',len(deg),deg,domain='loop_triangle')
        issue(o,'SMALL_NONZERO_TRIANGLE','review',len(small),small,domain='loop_triangle')
        issue(o,'DUPLICATE_FACE','warning',len(duplicate_faces),duplicate_faces,domain='polygon')
        seams=inspect_seams(m,world,edge_use)
        issue(o,'BOUNDARY_UNPAIRED_EXACT','review',len(seams['unpaired']),seams['unpaired'],domain='edge')
        issue(o,'BOUNDARY_COINCIDENT_OPPOSITE','info',len(seams['paired']),seams['paired'],domain='edge')
        issue(o,'BOUNDARY_AMBIGUOUS','review',len(seams['ambiguous']),seams['ambiguous'],domain='edge')
        issue(o,'NONMANIFOLD_EDGE','warning',len(nonman),nonman,domain='edge')
        issue(o,'WIRE_EDGE','review',len(wire),wire,domain='edge')
        issue(o,'VERTEX_WITHOUT_FACE','review',len(loose),loose,domain='vertex')
        issue(o,'NEAR_VERTEX','info',len(near),near,domain='vertex')
        # Coincident vertices can preserve UV seams/custom normals; no weld.
        scale=tuple(o.matrix_world.to_scale())
        issue(o,'WORLD_SCALE_NONUNIT','review',int(any(abs(s-1)>1e-5 for s in scale)),scale=list(scale))
        issue(o,'MIRRORED_TRANSFORM','review',int(o.matrix_world.to_3x3().determinant()<0))
        mats={p.material_index for p in m.polygons}; total_surfaces+=len(mats)
        missing=[p.index for p in m.polygons if p.material_index>=len(o.material_slots) or o.material_slots[p.material_index].material is None]
        issue(o,'MISSING_MATERIAL','review',len(missing),missing,domain='polygon')
        for i in mats:
            if i<len(o.material_slots) and o.material_slots[i].material: materials.add(o.material_slots[i].material.name)
        armatures=[x.object for x in o.modifiers if x.type=='ARMATURE' and x.object and x.use_vertex_groups]
        deform_names={b.name for a in armatures for b in a.data.bones if b.use_deform}
        bones.update((a.name,b.name) for a in armatures for b in a.data.bones)
        if armatures:
            groups={g.index for g in o.vertex_groups if g.name in deform_names}
            zero=[]; bad=[]; many=[]
            for v in verts:
                ws=[g.weight for g in v.groups if g.group in groups and g.weight>0]
                if not ws: zero.append(v.index)
                elif abs(sum(ws)-1)>weight_tol: bad.append(v.index)
                if len(ws)>4: many.append(v.index)
            issue(o,'NO_DEFORM_WEIGHT','warning',len(zero),zero,domain='vertex')
            issue(o,'WEIGHT_SUM','warning',len(bad),bad,domain='vertex')
            issue(o,'OVER_FOUR_INFLUENCES','review',len(many),many,domain='vertex')
        if ground:
            import bpy
            ev=o.evaluated_get(bpy.context.evaluated_depsgraph_get()); em=ev.to_mesh()
            try:
                below=[v.index for v in em.vertices if (ev.matrix_world@v.co).z*unit_scale < -ground_tol]
                issue(o,'BELOW_WORLD_GROUND','review',len(below),below,domain='evaluated_vertex')
            finally: ev.to_mesh_clear()
        rows.append(dict(name=o.name,vertices=len(verts),faces=len(m.polygons),triangles=len(m.loop_triangles),boundary_counts={k:len(v) for k,v in seams.items()},material_slots=len(o.material_slots),used_material_slots=len(mats),origin_m=list(o.matrix_world.translation*unit_scale),armatures=[a.name for a in armatures]))
    tri=sum(x['triangles'] for x in rows)
    if tri_budget and tri>tri_budget: issues.append(dict(object='(scope)',code='TRIANGLE_BUDGET',severity='review',count=tri-tri_budget,indices=[]))
    return dict(schema='mesh-forge/0.2',scope='base meshes in Object Mode; world transforms; optional evaluated ground at current frame',units='meters assuming Blender unit scale',excluded_custom_shapes=excluded,settings=dict(unit_scale=unit_scale,distance_m=distance,area_m2=area,weight_tolerance=weight_tol,triangle_budget=tri_budget,ground=ground,ground_tolerance_m=ground_tol),summary=dict(mesh_objects=len(rows),triangles=tri,vertices=sum(x['vertices'] for x in rows),used_materials=len(materials),used_material_slots=total_surfaces,bones=len(bones),bounds_m=[lo,hi] if math.isfinite(lo[0]) else None,issue_groups=dict(collections.Counter(x['severity'] for x in issues))),objects=rows,issues=issues)
