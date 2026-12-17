"""Conservative static-mesh repair, isolated copy only. Refuses uncertain inputs."""
import bpy,bmesh,math
from collections import Counter

def isolated(m):
    used={i for e in m.edges for i in e.vertices}|{i for p in m.polygons for i in p.vertices}
    return [v.index for v in m.vertices if v.index not in used]

def signature(m):
    m.calc_loop_triangles()
    uv=list(m.uv_layers)
    def corner(i):
        return (tuple(m.vertices[m.loops[i].vertex_index].co),tuple(m.corner_normals[i].vector),tuple(tuple(u.uv[i].vector) for u in uv))
    # Preserve orientation, each triangle's material, per-corner UV and normals.
    faces=Counter()
    for t in m.loop_triangles:
        c=tuple(corner(i) for i in t.loops)
        faces[(t.material_index,min(c,c[1:]+c[:1],c[2:]+c[:2]))]+=1
    edges=Counter((tuple(sorted(tuple(m.vertices[i].co) for i in e.vertices)),e.use_seam,e.use_edge_sharp) for e in m.edges)
    bounds=tuple((min(v.co[k] for v in m.vertices),max(v.co[k] for v in m.vertices)) for k in range(3)) if m.vertices else ()
    return (faces,edges,tuple(u.name for u in uv),tuple(x.name if x else None for x in m.materials),bounds)

# Shared UV selection (Blender 5.0+): editor state only.
_UV_SELECTION={'.uv_select_vert':'CORNER','.uv_select_edge':'CORNER','.uv_select_face':'FACE'}

def unsupported_attributes(m):
    allowed={'position','.edge_verts','.corner_vert','.corner_edge','material_index','sharp_edge','sharp_face','uv_seam'}|{u.name for u in m.uv_layers}
    allowed|={p+u.name for u in m.uv_layers for p in ('.vs.','.es.','.pn.')}
    result=[]
    for a in m.attributes:
        if a.name in _UV_SELECTION:
            if a.data_type=='BOOLEAN' and a.domain==_UV_SELECTION[a.name]:continue
        elif a.name in allowed or a.name.startswith('.select_'):continue
        result.append({'name':a.name,'data_type':a.data_type,'domain':a.domain})
    return result

def skipped(o,why):
    r={'status':'skipped','reasons':why}
    if 'unsupported_attributes' in why:r['unsupported_attributes']=unsupported_attributes(o.data)
    return None,r

def reasons(o):
    if o.type!='MESH': return ['not_mesh']
    m=o.data; why=[]
    if o.mode!='OBJECT': why.append('not_object_mode')
    if o.library or m.library or o.override_library: why.append('linked_or_override')
    if o.modifiers or o.constraints or o.parent or o.children: why.append('dependent_object')
    if o.animation_data or m.animation_data or m.shape_keys or o.vertex_groups: why.append('animation_or_deformation')
    if m.has_custom_normals: why.append('custom_normals')
    if o.particle_systems or o.instance_type!='NONE': why.append('particles_or_instancing')
    if any(s.link!='DATA' for s in o.material_slots): why.append('object_material_override')
    if unsupported_attributes(m): why.append('unsupported_attributes')
    if not m.polygons: why.append('no_surface')
    if any(not math.isfinite(x) for v in m.vertices for x in v.co):why.append('nonfinite')
    return why

def repair_copy(o, scene):
    why=reasons(o)
    if why:return skipped(o,why)
    ids=isolated(o.data)
    if not ids:return None,{'status':'skipped','reasons':['no_isolated_vertices']}
    before=signature(o.data); n=len(o.data.vertices)
    data=o.data.copy(); bm=bmesh.new(); obj=None
    try:
        bm.from_mesh(data); bmesh.ops.delete(bm,geom=[v for v in bm.verts if not v.link_edges and not v.link_faces],context='VERTS');bm.to_mesh(data);data.update()
        if len(data.vertices)!=n-len(ids) or signature(data)!=before:
            return None,{'status':'rejected','reasons':['surface_or_bounds_changed']}
        obj=o.copy();obj.data=data;obj.name=o.name+'__MF_CLEAN_COPY';obj.hide_render=True
        collection=bpy.data.collections.new('Mesh Forge | copia de revisión');scene.collection.children.link(collection);collection.objects.link(obj)
        obj.hide_set(True)
        if signature(o.data)!=before or len(o.data.vertices)!=n: raise RuntimeError('Source changed unexpectedly')
        return obj,{'status':'created','source':o.name,'copy':obj.name,'removed':len(ids),'vertices_before':n,'vertices_after':len(data.vertices),'surface_signature_equal':True,'hidden_by_default':True}
    finally:
        bm.free()
        if obj is None and data.users==0:bpy.data.meshes.remove(data)

def material_surface(m):
    """Ordered geometry, resolved material identity, shading, UVs and corner normals."""
    mats=list(m.materials)
    def material(p):return mats[p.material_index].as_pointer() if mats and 0<=p.material_index<len(mats) and mats[p.material_index] else None
    return (tuple(tuple(v.co) for v in m.vertices),tuple((tuple(e.vertices),e.use_seam,e.use_edge_sharp) for e in m.edges),tuple((tuple(p.vertices),p.use_smooth,material(p)) for p in m.polygons),tuple(tuple(n.vector) for n in m.corner_normals),tuple((u.name,u.active_render,tuple(tuple(v.vector) for v in u.uv)) for u in m.uv_layers),m.uv_layers.active_index)

def clean_slots_copy(o,scene):
    why=reasons(o)
    if why:return skipped(o,why)
    m=o.data
    if any(p.custom_shape==o for a in scene.objects if a.type=='ARMATURE' for p in a.pose.bones):return None,{'status':'skipped','reasons':['rig_custom_shape']}
    slots=list(m.materials);used={p.material_index for p in m.polygons}
    if not slots:return None,{'status':'skipped','reasons':['no_material_slots']}
    if any(i<0 or i>=len(slots) or slots[i] is None for i in used):return None,{'status':'skipped','reasons':['invalid_or_empty_used_slot']}
    unused=sorted(set(range(len(slots)))-used)
    if not unused:return None,{'status':'skipped','reasons':['no_unused_slots']}
    before=material_surface(m);original_indices=tuple(p.material_index for p in m.polygons)
    data=m.copy();obj=None;collection=None;ok=False
    try:
        kept=sorted(used);remap={old:new for new,old in enumerate(kept)}
        for i in reversed(unused):data.materials.pop(index=i)
        for p,old in zip(data.polygons,original_indices):p.material_index=remap[old]
        data.update()
        if material_surface(data)!=before or len(data.materials)!=len(kept):return None,{'status':'rejected','reasons':['surface_changed']}
        if material_surface(m)!=before or tuple(m.materials)!=tuple(slots) or tuple(p.material_index for p in m.polygons)!=original_indices:raise RuntimeError('Source changed unexpectedly')
        obj=o.copy();obj.data=data;obj.name=o.name+'__MF_SLOT_COPY';obj.hide_render=True
        collection=bpy.data.collections.new('Mesh Forge | copia de materiales');scene.collection.children.link(collection);collection.objects.link(obj);obj.hide_set(True)
        ok=True
        return obj,{'status':'created','source':o.name,'copy':obj.name,'slots_before':len(slots),'slots_after':len(kept),'removed_indices':unused,'material_surface_equal':True,'hidden_by_default':True,'limitations':['Material slot indices and active slot may change. Materials remain shared datablocks; no shader changes.']}
    finally:
        if not ok:
            if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
            if collection is not None:bpy.data.collections.remove(collection)
            if data.users==0:bpy.data.meshes.remove(data)


def consolidate_slots_copy(o,scene):
    """Consolidate repeated references to the SAME material datablock on a copy."""
    from .material_plan import plan_duplicate_slots
    why=reasons(o)
    if why:return skipped(o,why)
    m=o.data
    if any(p.custom_shape==o for a in scene.objects if a.type=='ARMATURE' for p in a.pose.bones):
        return None,{'status':'skipped','reasons':['rig_custom_shape']}
    slots=tuple(m.materials)
    original_indices=tuple(p.material_index for p in m.polygons)
    try:
        plan=plan_duplicate_slots([x.as_pointer() if x else None for x in slots],original_indices)
    except ValueError as e:
        return None,{'status':'skipped','reasons':[str(e)]}
    if not plan.removed_indices:
        return None,{'status':'skipped','reasons':['no_duplicate_slots']}
    before=material_surface(m)
    data=m.copy();obj=None;collection=None;ok=False
    try:
        for i in reversed(plan.removed_indices):data.materials.pop(index=i)
        for p,i in zip(data.polygons,plan.face_indices):p.material_index=i
        data.update()
        if material_surface(data)!=before or tuple(data.materials)!=tuple(slots[i] for i in plan.kept_indices):
            return None,{'status':'rejected','reasons':['surface_changed']}
        if material_surface(m)!=before or tuple(m.materials)!=slots or tuple(p.material_index for p in m.polygons)!=original_indices:
            raise RuntimeError('Source changed unexpectedly')
        obj=o.copy();obj.data=data;obj.name=o.name+'__MF_DUP_SLOT_COPY';obj.hide_render=True
        collection=bpy.data.collections.new('Mesh Forge | copia de materiales repetidos');scene.collection.children.link(collection);collection.objects.link(obj);obj.hide_set(True)
        ok=True
        return obj,{'status':'created','source':o.name,'copy':obj.name,'slots_before':len(slots),'slots_after':len(data.materials),'removed_indices':list(plan.removed_indices),'material_surface_equal':True,'hidden_by_default':True,'limitations':['Indices may change; material datablocks remain shared. No shaders merged or altered.']}
    finally:
        if not ok:
            if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
            if collection is not None:bpy.data.collections.remove(collection)
            if data.users==0:bpy.data.meshes.remove(data)


def _zero_triangle(m,p):
    if len(p.vertices)!=3:return False
    from fractions import Fraction
    a,b,c=[tuple(float(x) for x in m.vertices[i].co) for i in p.vertices]
    u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)]
    if any(u[i]*v[j]!=u[j]*v[i] for i,j in ((0,1),(0,2),(1,2))):return False
    u=[Fraction(b[i])-Fraction(a[i]) for i in range(3)]
    v=[Fraction(c[i])-Fraction(a[i]) for i in range(3)]
    return all(u[i]*v[j]==u[j]*v[i] for i,j in ((0,1),(0,2),(1,2)))

def _retained_signature(m, excluded=()):
    """Compare all surviving polygons, edges, vertex positions, normals and UVs."""
    ex=set(excluded); uv=list(m.uv_layers)
    def corner(i):
        return (tuple(m.vertices[m.loops[i].vertex_index].co),
                tuple(m.corner_normals[i].vector),
                tuple(tuple(u.uv[i].vector) for u in uv))
    faces=Counter()
    for p in m.polygons:
        if any(i in ex for i in p.vertices):continue
        c=tuple(corner(i) for i in p.loop_indices)
        faces[(p.material_index,p.use_smooth,min(c[i:]+c[:i] for i in range(len(c))))]+=1
    edges=Counter((tuple(sorted(tuple(m.vertices[i].co) for i in e.vertices)),
                   e.use_seam,e.use_edge_sharp) for e in m.edges if not any(i in ex for i in e.vertices))
    verts=Counter(tuple(v.co) for v in m.vertices if v.index not in ex)
    return faces,edges,verts,tuple((u.name,u.active_render) for u in uv),m.uv_layers.active_index,tuple(x.as_pointer() if x else None for x in m.materials)

def clean_isolated_zero_faces_copy(o,scene):
    """Remove only disconnected exact-collinear triangles, with unchanged bounds."""
    why=reasons(o)
    if why:return skipped(o,why)
    if any(p.custom_shape==o for a in scene.objects if a.type=='ARMATURE' for p in a.pose.bones):
        return None,{'status':'skipped','reasons':['rig_custom_shape']}
    m=o.data
    incidence=Counter(i for p in m.polygons for i in p.vertices)
    degree=Counter(i for e in m.edges for i in e.vertices)
    zero=[p for p in m.polygons if _zero_triangle(m,p)]
    candidates=[p for p in zero if all(incidence[i]==1 and degree[i]==2 for i in p.vertices)]
    ids={i for p in candidates for i in p.vertices}
    if not ids:return None,{'status':'skipped','reasons':['no_isolated_zero_triangles'],'zero_faces':len(zero)}
    if len(candidates)==len(m.polygons):return None,{'status':'skipped','reasons':['would_remove_all_faces']}
    before=signature(m); full=_retained_signature(m); expected=_retained_signature(m,ids)
    data=m.copy(); bm=bmesh.new(); obj=None;collection=None;ok=False
    try:
        bm.from_mesh(data);bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm,geom=[bm.verts[i] for i in sorted(ids)],context='VERTS')
        bm.to_mesh(data);data.update()
        if (_retained_signature(data)!=expected or signature(data)[-1]!=before[-1]
                or len(data.polygons)!=len(m.polygons)-len(candidates)):
            return None,{'status':'rejected','reasons':['retained_geometry_or_bounds_changed']}
        if _retained_signature(m)!=full or signature(m)!=before:raise RuntimeError('Source changed unexpectedly')
        obj=o.copy();obj.data=data;obj.name=o.name+'__MF_ZERO_FACE_COPY';obj.hide_render=True
        collection=bpy.data.collections.new('Mesh Forge | copia caras degeneradas');scene.collection.children.link(collection);collection.objects.link(obj);obj.hide_set(True)
        ok=True
        return obj,{'status':'created','source':o.name,'copy':obj.name,'removed_faces':len(candidates),'removed_vertices':len(ids),'zero_faces_remaining':len(zero)-len(candidates),'retained_signature_equal':True,'bounds_equal':True,'hidden_by_default':True}
    finally:
        bm.free()
        if not ok:
            if obj is not None:bpy.data.objects.remove(obj,do_unlink=True)
            if collection is not None:bpy.data.collections.remove(collection)
            if data.users==0:bpy.data.meshes.remove(data)
