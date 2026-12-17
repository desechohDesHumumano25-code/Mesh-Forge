"""Read-only skeleton and sampled deformation diagnostics for Blender 4.3."""
import math
import bpy
from .contact import _scope, _frames, _run, _positive

MAX_WORK=10_000_000

def _finite(v):return all(math.isfinite(x) for x in v)
def _area(coords,t):
    a,b,c=(coords[i] for i in t)
    return (b-a).cross(c-a).length/2

def audit_rig(objects,scene=None,start=None,end=None,subsamples=1,weight_tol=1e-4,length_tol=.01,area_tol=.25,max_influences=4):
    scene=scene or bpy.context.scene
    if scene != bpy.context.scene:raise ValueError('La escena debe ser la activa')
    for x,n in [(weight_tol,'Pesos'),(length_tol,'Longitud'),(area_tol,'Área')]:_positive(x,n)
    if not isinstance(max_influences,int) or max_influences<1:raise ValueError('Influencias inválidas')
    scale=scene.unit_settings.scale_length;_positive(scale,'Escala',False)
    bpy.context.view_layer.update()
    obs=list(dict.fromkeys(objects));meshes=_scope(obs)
    rigs={o for o in obs if o.type=='ARMATURE'}
    rigs.update(m.object for o in meshes for m in o.modifiers if m.type=='ARMATURE' and m.object and m.object.type=='ARMATURE')
    # Selecting a rig includes its bound meshes in the active view layer.
    meshes=_scope(meshes+[o for o in bpy.context.view_layer.objects if o.type=='MESH' and any(m.type=='ARMATURE' and m.object in rigs for m in o.modifiers)])
    rigs=sorted(rigs,key=lambda o:o.name);meshes=sorted(meshes,key=lambda o:o.name)
    if not rigs:raise ValueError('Seleccionar un esqueleto o una malla vinculada')
    frames=_frames(scene,start,end,subsamples)
    if len(frames)*(sum(len(o.data.vertices)+len(o.data.polygons) for o in meshes)+sum(len(a.data.bones) for a in rigs))>MAX_WORK:raise ValueError('Trabajo excesivo; dividir por rango o esqueleto')
    issues=[];rig_rows=[];mesh_rows=[];bases={}
    def issue(target,code,ids):
        if ids:issues.append(dict(target=target,code=code,count=len(ids),examples=ids[:100]))
    for a in rigs:
        bones=[]
        for b in a.data.bones:
            ln=(b.tail_local-b.head_local).length
            if not math.isfinite(ln) or ln<=0:issue(a.name,'INVALID_REST_LENGTH',[b.name])
            bones.append(dict(name=b.name,parent=b.parent.name if b.parent else None,deform=b.use_deform,connected=b.use_connect,rest_length_armature_units=ln,rest_length_world_m=(a.matrix_world.to_3x3()@(b.tail_local-b.head_local)).length*scale))
        issue(a.name,'MULTIPLE_ROOTS',[b['name'] for b in bones if b['parent'] is None] if sum(b['parent'] is None for b in bones)>1 else [])
        rig_rows.append(dict(name=a.name,bones=bones,roots=[b['name'] for b in bones if b['parent'] is None],world_scale=list(a.matrix_world.to_scale())))
    for o in meshes:
        mods=[m for m in o.modifiers if m.type=='ARMATURE' and m.show_viewport]
        if not mods:continue
        compatible=len(mods)==1 and mods[0].object in rigs and mods[0].use_vertex_groups and not mods[0].use_bone_envelopes and not mods[0].vertex_group
        row=dict(name=o.name,armatures=[m.object.name if m.object else None for m in mods],vertices=len(o.data.vertices),weight_status='CHECKED' if compatible else 'UNSUPPORTED_BINDING')
        if compatible:
            names={b.name for b in mods[0].object.data.bones if b.use_deform};groups={g.index for g in o.vertex_groups if g.name in names}
            missing=[];bad=[];many=[]
            for v in o.data.vertices:
                w=[g.weight for g in v.groups if g.group in groups and g.weight>0]
                if not w:missing.append(v.index)
                elif abs(sum(w)-1)>weight_tol:bad.append(v.index)
                if len(w)>max_influences:many.append(v.index)
            for c,ids in [('NO_DEFORM_WEIGHT',missing),('WEIGHT_SUM',bad),('INFLUENCE_BUDGET',many)]:issue(o.name,c,ids)
            row.update(unweighted=len(missing),non_normalized=len(bad),over_influence_budget=len(many))
        # Only a single armature modifier, no shape keys, no other evaluated modifier.
        # Compare local surface area; rigid object movement is excluded.
        if compatible and len([m for m in o.modifiers if m.show_viewport])==1 and o.data.shape_keys is None:
            o.data.calc_loop_triangles();ts=[tuple(t.vertices) for t in o.data.loop_triangles];co=[v.co.copy() for v in o.data.vertices];ars=[_area(co,t) for t in ts]
            bases[o.name]=(o,ts,ars);row['area_status']='SAMPLED_LOCAL_TRIANGLE_AREA'
        else:row['area_status']='UNSUPPORTED_MODIFIER_OR_SHAPE_KEY'
        mesh_rows.append(row)
    def each(f,deps):
        rb=[];rm=[]
        for a in rigs:
            ev=a.evaluated_get(deps);worst=0.;changed=[];invalid=[];scaled=[]
            for p in ev.pose.bones:
                rest=p.bone.length;length=(p.tail-p.head).length
                if rest<=0 or not math.isfinite(length):invalid.append(p.name);continue
                delta=abs(length/rest-1);worst=max(worst,delta)
                if delta>length_tol:changed.append(dict(bone=p.name,ratio=length/rest))
                sc=p.matrix.to_scale()
                if not _finite(sc):invalid.append(p.name)
                elif any(abs(x-1)>length_tol for x in sc):scaled.append(dict(bone=p.name,pose_matrix_scale=list(sc)))
            rb.append(dict(rig=a.name,max_length_change_ratio=worst,length_alerts=changed,scale_alerts=scaled,invalid_bones=invalid,world_scale=list(ev.matrix_world.to_scale())))
        for name,(o,ts,ars) in bases.items():
            ev=o.evaluated_get(deps);m=ev.to_mesh()
            try:
                m.calc_loop_triangles();tri=[tuple(t.vertices) for t in m.loop_triangles]
                if len(m.vertices)!=len(o.data.vertices) or tri!=ts:
                    rm.append(dict(mesh=name,status='TOPOLOGY_CHANGED'));continue
                co=[v.co.copy() for v in m.vertices]
                if any(not _finite(v) for v in co):rm.append(dict(mesh=name,status='NONFINITE'));continue
                changed=[];worst=0.;collapsed=0;excluded=0;worst_triangle=None;worst_ratio=None
                for i,(t,ar) in enumerate(zip(ts,ars)):
                    if not math.isfinite(ar) or ar<=1e-12:excluded+=1;continue
                    ratio=_area(co,t)/ar;delta=abs(ratio-1)
                    if worst_triangle is None or delta>worst:worst=delta;worst_triangle=i;worst_ratio=ratio
                    if ratio<=1e-6:collapsed+=1
                    if delta>area_tol:changed.append(dict(triangle=i,ratio=ratio))
                if worst_triangle is None:
                    rm.append(dict(mesh=name,status='NO_VALID_REST_TRIANGLES',excluded_rest_triangles=excluded));continue
                rm.append(dict(mesh=name,status='CHECKED',max_area_change_ratio=worst,worst_triangle=worst_triangle,worst_triangle_area_ratio=worst_ratio,area_alert_count=len(changed),collapsed_count=collapsed,excluded_rest_triangles=excluded,examples=changed[:30]))
            finally:ev.to_mesh_clear()
        return dict(frame=f,rigs=rb,meshes=rm)
    rows=_run(scene,frames,each);rr=[(r['frame'],x) for r in rows for x in r['rigs']];mm=[(r['frame'],x) for r in rows for x in r['meshes'] if x['status']=='CHECKED'];worst=max(rr,key=lambda x:x[1]['max_length_change_ratio']);wa=max(mm,key=lambda x:x[1]['max_area_change_ratio']) if mm else None
    return dict(schema='mesh-forge/rig/0.5',settings=dict(weight_tolerance=weight_tol,length_change_tolerance=length_tol,area_change_tolerance=area_tol,max_influences=max_influences),rigs=rig_rows,meshes=mesh_rows,issues=issues,frames=rows,summary=dict(rigs=len(rigs),bones=sum(len(x['bones']) for x in rig_rows),bound_meshes=len(mesh_rows),samples=len(rows),static_issue_groups=len(issues),samples_with_length_alerts=sum(any(x['length_alerts'] for x in r['rigs']) for r in rows),max_length_change_ratio=worst[1]['max_length_change_ratio'],worst_length_frame=worst[0],area_checked_meshes=len(bases),samples_with_area_alerts=sum(any(x.get('area_alert_count',0) for x in r['meshes']) for r in rows),max_area_change_ratio=wa[1]['max_area_change_ratio'] if wa else None,worst_area_mesh=wa[1]['mesh'] if wa else None,worst_area_frame=wa[0] if wa else None,inconclusive_mesh_samples=sum(x['status']!='CHECKED' for r in rows for x in r['meshes'])),limitations=['Bone length measured in armature space, not physical anatomy. Pose matrix scale includes inherited transforms.','Multiple roots, length changes and area changes can be intentional.','Area ratio is a local triangle deformation proxy, not volume or joint-angle validation. Small rest triangles excluded.','Only supported single-armature modifier stacks without shape keys; no topology-changing modifiers, envelope or masked weight diagnostics.','Samples only; active animation evaluation, no continuous guarantee. No file writes or mesh/rig corrections.'])
