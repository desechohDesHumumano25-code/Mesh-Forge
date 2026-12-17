"""Opt-in static grouping on isolated copies. No vertex welding or decimation."""
from collections import Counter
import math
import bpy
from .repair import reasons as repair_reasons, unsupported_attributes


def material_supported(m):
    if m is None or m.animation_data: return False
    if not m.use_nodes: return True
    t=m.node_tree
    if t.animation_data or len(t.nodes)!=2: return False
    if sorted(n.type for n in t.nodes)!=['BSDF_PRINCIPLED','OUTPUT_MATERIAL']: return False
    return len(t.links)==1 and t.links[0].from_node.type=='BSDF_PRINCIPLED' and t.links[0].to_socket.name=='Surface'


def eligible(o):
    why=[x for x in repair_reasons(o) if x not in ('dependent_object','custom_normals')]
    if o.type!='MESH': return why
    if o.modifiers or o.constraints or o.children: why.append('dependent_mesh')
    p=o.parent
    while p:
        if p.type!='EMPTY' or p.animation_data or p.constraints or p.instance_type!='NONE':
            why.append('nonstatic_parent');break
        p=p.parent
    if o.rigid_body or o.rigid_body_constraint or o.keys() or o.data.keys(): why.append('metadata_or_physics')
    if o.hide_get() or o.hide_render or o.hide_select: why.append('hidden_or_locked')
    if not all(math.isfinite(x) for row in o.matrix_world for x in row): why.append('nonfinite_transform')
    # Translation-only world matrices: no normal transform or scale ambiguity.
    if any(abs(o.matrix_world[i][j]-(1 if i==j else 0))>1e-7 for i in range(3) for j in range(3)): why.append('nontranslation_transform')
    if not o.material_slots or any(not material_supported(s.material) for s in o.material_slots): why.append('material_not_constant')
    if len(o.data.uv_layers)>1: why.append('multiple_uv_layers')
    # Reject loose geometry: grouping targets rendered static surfaces only.
    used={v for p in o.data.polygons for v in p.vertices}
    if len(used)!=len(o.data.vertices): why.append('loose_vertices')
    edges={tuple(sorted(e)) for p in o.data.polygons for e in p.edge_keys}
    if len(edges)!=len(o.data.edges): why.append('loose_edges')
    return sorted(set(why))


def inventory(objects):
    obs=[o for o in objects if o.type=='MESH']; mats=set();slots=tris=verts=0
    for o in obs:
        m=o.data;m.calc_loop_triangles();tris+=len(m.loop_triangles);verts+=len(m.vertices)
        used={p.material_index for p in m.polygons};slots+=len(used)
        mats.update(o.material_slots[i].material.name if i<len(o.material_slots) and o.material_slots[i].material else None for i in used)
    return dict(meshes=len(obs),triangles=tris,vertices=verts,used_material_slots=slots,distinct_materials=len(mats))


def plan(objects):
    obs=list(dict.fromkeys(objects)); failures={o.name:eligible(o) for o in obs};failures={k:v for k,v in failures.items() if v}
    if len(obs)<2: failures['selection']=['need_two_meshes']
    if len({o.parent for o in obs})>1: failures['selection']=['different_parents']
    if len({tuple(u.name for u in o.data.uv_layers) for o in obs if o.type=='MESH'})>1: failures['uv']=['incompatible_uv_layout']
    if len({tuple(o.color) for o in obs})>1: failures['color']=['different_object_colors']
    # Restrict to one visibility/render policy and no custom object display features.
    flags=('visible_camera','visible_diffuse','visible_glossy','visible_transmission','visible_volume_scatter','visible_shadow','display_type','show_wire','show_all_edges','pass_index')
    if len({tuple(getattr(o,k,None) for k in flags) for o in obs})>1: failures['visibility']=['different_render_or_display_flags']
    report = {'status':'blocked' if failures else 'eligible','sources':[o.name for o in obs],'before':inventory(obs),'reasons':failures,'scope':'static visual meshes, explicitly selected; not collision or gameplay equivalence'}
    details={o.name:unsupported_attributes(o.data) for o in obs if o.type=='MESH' and 'unsupported_attributes' in failures.get(o.name,[])}
    if details:report['unsupported_attributes']=details
    return report


def signature(objects):
    faces=Counter();verts=Counter();edges=Counter()
    def q(v,n):return tuple(round(float(x),n) for x in v)
    for o in objects:
        m=o.data;m.calc_loop_triangles();uv=list(m.uv_layers)
        def pos(i):return q(o.matrix_world @ m.vertices[i].co,6)
        def corner(i):return (pos(m.loops[i].vertex_index),q(m.corner_normals[i].vector,5),tuple(q(u.uv[i].vector,6) for u in uv))
        for v in m.vertices:verts[pos(v.index)]+=1
        for e in m.edges:edges[(tuple(sorted(pos(i) for i in e.vertices)),e.use_seam,e.use_edge_sharp)]+=1
        for t in m.loop_triangles:
            c=tuple(corner(i) for i in t.loops);p=m.polygons[t.polygon_index]
            mat=o.material_slots[t.material_index].material.name if t.material_index<len(o.material_slots) and o.material_slots[t.material_index].material else None
            faces[(mat,p.use_smooth,min(c,c[1:]+c[:1],c[2:]+c[:2]))]+=1
    return faces,verts,edges


def group_copy(objects,context):
    obs=list(dict.fromkeys(objects));r=plan(obs)
    if r['status']!='eligible':return None,r
    if context.mode!='OBJECT':r.update(status='blocked',reasons={'context':['not_object_mode']});return None,r
    before=signature(obs);old_selection=list(context.selected_objects);old_active=context.view_layer.objects.active
    col=bpy.data.collections.new('Mesh Forge | agrupación experimental');context.scene.collection.children.link(col)
    copies=[];data=[];result=None
    try:
        for o in obs:
            c=o.copy();c.data=o.data.copy();data.append(c.data);c.parent=None;c.matrix_world=o.matrix_world.copy();col.objects.link(c);copies.append(c)
        for o in context.selected_objects:o.select_set(False)
        for c in copies:c.select_set(True)
        context.view_layer.objects.active=copies[0];context.view_layer.update()
        if bpy.ops.object.join()!={'FINISHED'}:raise RuntimeError('join_failed')
        c=context.view_layer.objects.active;context.view_layer.update()
        after=inventory([c]);same=signature([c])==before
        r.update(after=after,surface_signature_equal=same,position_precision=1e-6,normal_precision=1e-5)
        if not same or after['triangles']!=r['before']['triangles'] or after['vertices']!=r['before']['vertices']:
            r.update(status='rejected',reasons={'comparison':['geometry_signature_changed']});return None,r
        if signature(obs)!=before:raise RuntimeError('source_geometry_changed')
        c.name='MF_GROUPED_COPY';c.hide_render=True;c.hide_set(True);result=c
        r.update(status='created',copy=c.name,hidden_by_default=True,source_signature_equal=True)
        return c,r
    finally:
        for c in list(col.objects):
            if c!=result:bpy.data.objects.remove(c,do_unlink=True)
        if result is None:bpy.data.collections.remove(col)
        for m in data:
            if m.users==0:bpy.data.meshes.remove(m)
        for o in context.selected_objects:o.select_set(False)
        for o in old_selection:o.select_set(True)
        context.view_layer.objects.active=old_active
