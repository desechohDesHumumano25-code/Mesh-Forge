"""Conservative freshness tracking and explicit geometry navigation; no repair."""
import os
import bpy
import bmesh
from bpy.app.handlers import persistent
from .core import audit

# UI-only controls intentionally excluded. A scene's integrated snapshot is historical.
SETTINGS=('mf_selected','mf_distance','mf_budget','mf_profile','mf_palette','mf_palette_tol','mf_flat','mf_style_custom','mf_min_roughness','mf_max_metallic','mf_max_texture','mf_max_slots',
          'mf_contact_mode','mf_contact_tol','mf_contact_plane','mf_contact_range','mf_contact_start','mf_contact_end','mf_contact_sub',
          'mf_rig_length','mf_rig_area','mf_anatomy_map','mf_anatomy_sym','mf_integrated_glb','mf_glb_baseline','mf_glb_markers','mf_validator')
_state={}

def external_stamp(path):
    if not path:return None
    path=bpy.path.abspath(path)
    try:
        s=os.stat(path);return (path,s.st_size,s.st_mtime_ns)
    except OSError:return (path,None,None)

def signature(context):
    s=context.scene
    objects=context.selected_objects if s.mf_selected else context.view_layer.objects
    return (context.view_layer.name,tuple(sorted((o.name,o.as_pointer()) for o in objects)),
            s.frame_current,s.frame_subframe,s.unit_settings.scale_length,
            tuple(getattr(s,k) for k in SETTINGS),
            tuple(external_stamp(getattr(s,k)) for k in ('mf_anatomy_map','mf_integrated_glb','mf_glb_baseline','mf_validator')))

def capture(context):
    _state[context.scene.as_pointer()]={'signature':signature(context),'reason':None}

def invalidate(reason):
    for x in _state.values():
        if x['reason'] is None:x['reason']=reason

def status(context):
    x=_state.get(context.scene.as_pointer())
    if x is None:return 'Sin seguimiento; repetir auditoría'
    if x['reason']:return x['reason']
    if context.mode!='OBJECT':return 'Fuera de modo Objeto; repetir auditoría'
    if x['signature']!=signature(context):return 'Cambió alcance, cuadro, configuración o archivo externo'
    return None

@persistent
def on_update(scene,depsgraph):
    # Scene updates alone can be caused by UI controls. Inputs checked separately.
    if any(not isinstance(u.id,bpy.types.Scene) for u in depsgraph.updates):
        invalidate('Blender notificó cambios; repetir auditoría')

@persistent
def on_reset(*args):
    invalidate('Carga, undo o redo; repetir auditoría')

def register():
    for handlers,fn in ((bpy.app.handlers.depsgraph_update_post,on_update),(bpy.app.handlers.load_post,on_reset),(bpy.app.handlers.undo_post,on_reset),(bpy.app.handlers.redo_post,on_reset)):
        if fn not in handlers:handlers.append(fn)

def unregister():
    for handlers,fn in ((bpy.app.handlers.depsgraph_update_post,on_update),(bpy.app.handlers.load_post,on_reset),(bpy.app.handlers.undo_post,on_reset),(bpy.app.handlers.redo_post,on_reset)):
        if fn in handlers:handlers.remove(fn)
    _state.clear()

def geometry_issue(report,number):
    return report['modules']['geometry']['report']['issues'][number]

def locate(context,report,number,elements=True):
    context.view_layer.update()
    reason=status(context)
    if reason:raise ValueError(reason)
    item=geometry_issue(report,number)
    ob=context.view_layer.objects.get(item['object'])
    if ob is None or ob.type!='MESH' or not ob.visible_get(view_layer=context.view_layer) or ob.hide_select:
        raise ValueError('Objeto ausente, oculto o no seleccionable')
    if not elements:
        for o in context.selected_objects:o.select_set(False)
        ob.select_set(True);context.view_layer.objects.active=ob
        return 0
    domain=item.get('domain');ids=item.get('indices',[])
    if domain not in ('vertex','edge','polygon','loop_triangle') or not ids:
        raise ValueError('Sin índices de malla base localizables')
    if ob.data.users!=1 or ob.library or ob.data.library or not ob.data.is_editable or ob.override_library:
        raise ValueError('Malla compartida o vinculada; usar selección de objeto')
    # Revalidate the exact finding against live data before selecting an index.
    settings=report['modules']['geometry']['report']['settings']
    now=audit([ob],settings['unit_scale'],settings['distance_m'],area=settings['area_m2'],weight_tol=settings['weight_tolerance'])
    matches=[x for x in now['issues'] if x['code']==item['code'] and x.get('domain')==domain and x['indices']==ids and x['count']==item['count']]
    if not matches:raise ValueError('El hallazgo ya no coincide con la malla actual')
    m=ob.data
    if domain=='loop_triangle':
        m.calc_loop_triangles();ids=sorted({m.loop_triangles[i].polygon_index for i in ids});domain='polygon'
    seq={'vertex':m.vertices,'edge':m.edges,'polygon':m.polygons}[domain]
    if any(i<0 or i>=len(seq) or seq[i].hide for i in ids):raise ValueError('Índices inválidos o elementos ocultos')
    for o in context.selected_objects:o.select_set(False)
    ob.select_set(True);context.view_layer.objects.active=ob
    # Explicitly enter edit mode for navigation; no mesh data or transforms changed intentionally.
    modes={'vertex':(True,False,False),'edge':(False,True,False),'polygon':(False,False,True)}
    context.tool_settings.mesh_select_mode=modes[domain]
    bpy.ops.object.mode_set(mode='EDIT')
    bm=bmesh.from_edit_mesh(m)
    for group in (bm.faces,bm.edges,bm.verts):
        for e in group:e.select_set(False)
    bm.select_history.clear()
    group={'vertex':bm.verts,'edge':bm.edges,'polygon':bm.faces}[domain];group.ensure_lookup_table()
    for i in ids:group[i].select_set(True)
    bm.select_flush_mode();bmesh.update_edit_mesh(m,loop_triangles=False,destructive=False)
    invalidate('Navegación en modo Edición; repetir auditoría al terminar')
    return len(ids)
