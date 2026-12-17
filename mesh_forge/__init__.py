bl_info={"name":"Mesh Forge – Asset Audit","author":"Mesh Forge contributors","version":(1,0,0),"blender":(4,3,0),"location":"View3D > Sidebar > Mesh Forge","description":"Game asset audit and conservative copy repair","category":"Mesh"}
import bpy,json,subprocess,os
from bpy.props import BoolProperty,FloatProperty,IntProperty,StringProperty,EnumProperty
from bpy_extras.io_utils import ExportHelper,ImportHelper
from .core import audit
from .repair import repair_copy, clean_slots_copy, consolidate_slots_copy, clean_isolated_zero_faces_copy
from . import profiles
from .style import audit_style, PROFILES
from .contact import audit_ground, audit_pair, _scope
from .rig import audit_rig
from .anatomy import audit_anatomy
from .optimizer import plan,group_copy
from .export_audit import inspect,compare
from .integrated import run as integrated_run
from . import navigation as nav
_INTEGRATED={}
_GLBS={}
_OPT={}
_ANATOMY={}
_RIG={}
_CACHE={}
_STYLE={}
_CONTACT={}

class MF_OT_scan(bpy.types.Operator):
    bl_idname='meshforge.scan'; bl_label='Auditar geometría'
    @classmethod
    def poll(cls,context): return context.mode=='OBJECT'
    def execute(self,context):
        s=context.scene; obs=context.selected_objects if s.mf_selected else context.view_layer.objects
        r=audit(obs,s.unit_settings.scale_length,s.mf_distance,tri_budget=s.mf_budget,ground=s.mf_ground)
        r['frame']=s.frame_current; r['selection_only']=s.mf_selected
        _CACHE[s.as_pointer()]=r
        self.report({'INFO'},f"{r['summary']['mesh_objects']} mallas; {len(r['issues'])} grupos de hallazgos")
        return {'FINISHED'}
class MF_OT_style(bpy.types.Operator):
    bl_idname='meshforge.style'; bl_label='Auditar materiales y estilo'
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT'
    def execute(self,context):
        s=context.scene; obs=context.selected_objects if s.mf_selected else context.view_layer.objects
        try:r=audit_style(obs,s.mf_profile,s.mf_palette,s.mf_palette_tol,profiles.overrides(s))
        except ValueError as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        _STYLE[s.as_pointer()]=r
        self.report({'INFO'},f"{r['summary']['materials']} materiales; {len(r['issues'])} hallazgos")
        return {'FINISHED'}
class MF_OT_style_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.style_export';bl_label='Guardar informe de estilo';filename_ext='.json'
    def execute(self,context):
        r=_STYLE.get(context.scene.as_pointer())
        if not r:self.report({'ERROR'},'Primero auditar estilo');return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f:json.dump(r,f,ensure_ascii=False,indent=2,allow_nan=False)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.export'; bl_label='Guardar informe JSON'; filename_ext='.json'
    def execute(self,context):
        r=_CACHE.get(context.scene.as_pointer())
        if not r: self.report({'ERROR'},'Primero ejecutar auditoría'); return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f: json.dump(r,f,indent=2,ensure_ascii=False,allow_nan=False)
        except (OSError,ValueError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_focus(bpy.types.Operator):
    bl_idname='meshforge.focus'; bl_label='Seleccionar objeto'; target:StringProperty()
    @classmethod
    def poll(cls,context): return context.mode=='OBJECT'
    def execute(self,context):
        ob=context.view_layer.objects.get(self.target)
        if not ob or ob.hide_get() or ob.hide_select: return {'CANCELLED'}
        for o in context.selected_objects:o.select_set(False)
        ob.select_set(True);context.view_layer.objects.active=ob
        return {'FINISHED'}
class MF_OT_khronos(bpy.types.Operator,ImportHelper):
    bl_idname='meshforge.khronos'; bl_label='Validar GLB con Khronos'; filename_ext='.glb'
    filter_glob:StringProperty(default='*.glb;*.gltf',options={'HIDDEN'})
    def execute(self,context):
        exe=bpy.path.abspath(context.scene.mf_validator)
        if not exe or not os.path.isfile(exe): self.report({'ERROR'},'Elegir ejecutable Khronos primero');return {'CANCELLED'}
        try:
            p=subprocess.run([exe,'-o',self.filepath],capture_output=True,text=True,timeout=60)
            r=json.loads(p.stdout); out=self.filepath+'.meshforge.khronos.json'
            with open(out,'x',encoding='utf8') as f:json.dump(r,f,indent=2)
            i=r['issues']; self.report({'INFO'},f"Khronos: {i['numErrors']} errores, {i['numWarnings']} advertencias. JSON: {out}")
        except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_repair(bpy.types.Operator):
    bl_idname='meshforge.repair_copy'; bl_label='Quitar vértices aislados en copia'; bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context): return context.mode=='OBJECT' and context.active_object is not None and context.active_object.type=='MESH'
    def invoke(self,context,event): return context.window_manager.invoke_confirm(self,event)
    def execute(self,context):
        ob=context.active_object
        if any(p.custom_shape==ob for a in context.scene.objects if a.type=='ARMATURE' for p in a.pose.bones):
            self.report({'WARNING'},'Forma auxiliar del rig excluida');return {'CANCELLED'}
        new,r=repair_copy(ob,context.scene)
        if new is None:self.report({'WARNING'},', '.join(r['reasons']));return {'CANCELLED'}
        self.report({'INFO'},f"Copia oculta creada: {r['removed']} vértices aislados retirados. Original intacto")
        return {'FINISHED'}
class MF_OT_clean_slots(bpy.types.Operator):
    bl_idname='meshforge.clean_slots_copy';bl_label='Quitar ranuras sin uso en copia';bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT' and context.active_object is not None and context.active_object.type=='MESH'
    def invoke(self,context,event):return context.window_manager.invoke_confirm(self,event)
    def execute(self,context):
        new,r=clean_slots_copy(context.active_object,context.scene)
        if new is None:self.report({'WARNING'},', '.join(r['reasons']));return {'CANCELLED'}
        self.report({'INFO'},f"Copia oculta: {r['slots_before']} → {r['slots_after']} ranuras. Índices pueden cambiar")
        return {'FINISHED'}
class MF_OT_consolidate_slots(bpy.types.Operator):
    bl_idname='meshforge.consolidate_slots_copy';bl_label='Consolidar ranuras repetidas en copia';bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT' and context.active_object is not None and context.active_object.type=='MESH'
    def invoke(self,context,event):return context.window_manager.invoke_confirm(self,event)
    def execute(self,context):
        new,r=consolidate_slots_copy(context.active_object,context.scene)
        if new is None:self.report({'WARNING'},', '.join(r['reasons']));return {'CANCELLED'}
        self.report({'INFO'},f"Copia oculta: {r['slots_before']} → {r['slots_after']} ranuras. Materiales compartidos")
        return {'FINISHED'}
class MF_OT_zero_faces(bpy.types.Operator):
    bl_idname='meshforge.clean_zero_faces_copy';bl_label='Quitar triángulos nulos aislados en copia';bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT' and context.active_object is not None and context.active_object.type=='MESH'
    def invoke(self,context,event):return context.window_manager.invoke_confirm(self,event)
    def execute(self,context):
        new,r=clean_isolated_zero_faces_copy(context.active_object,context.scene)
        if new is None:self.report({'WARNING'},', '.join(r['reasons']));return {'CANCELLED'}
        self.report({'INFO'},f"Copia oculta: {r['removed_faces']} triángulos nulos aislados retirados")
        return {'FINISHED'}
class MF_OT_profile_seed(bpy.types.Operator):
    bl_idname='meshforge.profile_seed';bl_label='Copiar valores del perfil base';bl_options={'UNDO'}
    def execute(self,context):profiles.seed(context.scene);return {'FINISHED'}
class MF_OT_profile_save(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.profile_save';bl_label='Guardar perfil JSON';filename_ext='.json'
    def execute(self,context):
        try:profiles.save(context.scene,self.filepath)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_profile_load(bpy.types.Operator,ImportHelper):
    bl_idname='meshforge.profile_load';bl_label='Cargar perfil JSON';filename_ext='.json';bl_options={'UNDO'}
    def execute(self,context):
        try:profiles.load(context.scene,self.filepath)
        except (OSError,ValueError,TypeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_contact(bpy.types.Operator):
    bl_idname='meshforge.contact';bl_label='Auditar contactos'
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT'
    def execute(self,context):
        s=context.scene;obs=_scope(context.selected_objects)
        _CONTACT.pop(s.as_pointer(),None)
        kw=dict(scene=s,tolerance_m=s.mf_contact_tol,subsamples=s.mf_contact_sub)
        if s.mf_contact_range:kw.update(start=s.mf_contact_start,end=s.mf_contact_end)
        try:
            if s.mf_contact_mode=='GROUND':r=audit_ground(obs,plane_m=s.mf_contact_plane,**kw)
            else:
                if len(obs)!=2:raise ValueError('Seleccionar exactamente dos mallas')
                r=audit_pair(*sorted(obs,key=lambda o:o.name),**kw)
        except (ValueError,RuntimeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        _CONTACT[s.as_pointer()]=r
        self.report({'INFO'},f"Contacto: {r['summary']['samples']} muestras; revisar JSON")
        return {'FINISHED'}
class MF_OT_contact_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.contact_export';bl_label='Guardar informe de contactos';filename_ext='.json'
    def execute(self,context):
        r=_CONTACT.get(context.scene.as_pointer())
        if not r:self.report({'ERROR'},'Primero auditar contactos');return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f:json.dump(r,f,ensure_ascii=False,indent=2,allow_nan=False)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_rig(bpy.types.Operator):
    bl_idname='meshforge.rig';bl_label='Auditar rig y deformación'
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT'
    def execute(self,context):
        s=context.scene;_RIG.pop(s.as_pointer(),None)
        kw=dict(scene=s,length_tol=s.mf_rig_length,area_tol=s.mf_rig_area,subsamples=s.mf_contact_sub)
        if s.mf_contact_range:kw.update(start=s.mf_contact_start,end=s.mf_contact_end)
        try:r=audit_rig(context.selected_objects,**kw)
        except (ValueError,RuntimeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        _RIG[s.as_pointer()]=r;self.report({'INFO'},f"Rig: {r['summary']['bones']} huesos; {r['summary']['samples']} muestras")
        return {'FINISHED'}
class MF_OT_rig_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.rig_export';bl_label='Guardar informe de rig';filename_ext='.json'
    def execute(self,context):
        r=_RIG.get(context.scene.as_pointer())
        if not r:self.report({'ERROR'},'Primero auditar rig');return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f:json.dump(r,f,ensure_ascii=False,indent=2,allow_nan=False)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_anatomy(bpy.types.Operator):
    bl_idname='meshforge.anatomy';bl_label='Auditar proporciones y flexión'
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT'
    def execute(self,context):
        s=context.scene;_ANATOMY.pop(s.as_pointer(),None)
        try:
            rigs=[o for o in context.selected_objects if o.type=='ARMATURE']
            if len(rigs)!=1:raise ValueError('Seleccionar exactamente un esqueleto')
            config={}
            if s.mf_anatomy_map:
                with open(bpy.path.abspath(s.mf_anatomy_map),encoding='utf8') as f:config=json.load(f)
                if not isinstance(config,dict) or 'mapping' not in config:raise ValueError('JSON requiere mapping')
            kw=dict(scene=s,mapping=config.get('mapping'),bend_limits=config.get('bend_limits'),symmetry_tol=s.mf_anatomy_sym,subsamples=s.mf_contact_sub)
            if s.mf_contact_range:kw.update(start=s.mf_contact_start,end=s.mf_contact_end)
            r=audit_anatomy(rigs[0],**kw)
        except (ValueError,RuntimeError,OSError,TypeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        _ANATOMY[s.as_pointer()]=r;self.report({'INFO'},f"Anatomía: {r['summary']['samples']} muestras; revisar JSON")
        return {'FINISHED'}
class MF_OT_anatomy_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.anatomy_export';bl_label='Guardar informe anatómico';filename_ext='.json'
    def execute(self,context):
        r=_ANATOMY.get(context.scene.as_pointer())
        if not r:self.report({'ERROR'},'Primero auditar anatomía');return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f:json.dump(r,f,ensure_ascii=False,indent=2,allow_nan=False)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_optimize(bpy.types.Operator):
    bl_idname='meshforge.optimize_plan';bl_label='Evaluar agrupación estática'
    def execute(self,context):
        r=plan(context.selected_objects);_OPT[context.scene.as_pointer()]=r
        self.report({'INFO'},f"Agrupación: {r['status']}; {r['before']['meshes']} mallas")
        return {'FINISHED'}
class MF_OT_group_copy(bpy.types.Operator):
    bl_idname='meshforge.group_copy';bl_label='Agrupar selección en copia oculta';bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT' and len(context.selected_objects)>=2
    def invoke(self,context,event):return context.window_manager.invoke_confirm(self,event)
    def execute(self,context):
        try:c,r=group_copy(context.selected_objects,context)
        except (ValueError,RuntimeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        _OPT[context.scene.as_pointer()]=r
        if c is None:self.report({'WARNING'},str(r['reasons']));return {'CANCELLED'}
        self.report({'INFO'},'Copia oculta creada; originales intactos');return {'FINISHED'}
class MF_OT_opt_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.opt_export';bl_label='Guardar informe de optimización';filename_ext='.json'
    def execute(self,context):
        r=_OPT.get(context.scene.as_pointer())
        if not r:self.report({'ERROR'},'Primero evaluar');return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f:json.dump(r,f,ensure_ascii=False,indent=2,allow_nan=False)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_glb_audit(bpy.types.Operator,ImportHelper):
    bl_idname='meshforge.glb_audit';bl_label='Auditar GLB y comparar referencia';filename_ext='.glb'
    filter_glob:StringProperty(default='*.glb',options={'HIDDEN'})
    def execute(self,context):
        s=context.scene;exe=bpy.path.abspath(s.mf_validator) if s.mf_validator else None
        markers=[x.strip() for x in s.mf_glb_markers.split(',') if x.strip()]
        try:
            r=inspect(self.filepath,exe,markers)
            if s.mf_glb_baseline:
                baseline=inspect(bpy.path.abspath(s.mf_glb_baseline),exe,markers)
                r['baseline_comparison']=compare(baseline,r)
                r['baseline_sha256']=baseline['sha256']
            _GLBS[s.as_pointer()]=r
        except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError) as e:
            _GLBS.pop(s.as_pointer(),None);self.report({'ERROR'},str(e));return {'CANCELLED'}
        self.report({'INFO'},f"GLB: {len(r['issues'])} alertas; Khronos: {r['khronos']['status']}");return {'FINISHED'}
class MF_OT_glb_report(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.glb_report';bl_label='Guardar auditoría GLB';filename_ext='.json'
    def execute(self,context):
        r=_GLBS.get(context.scene.as_pointer())
        if r is None:return {'CANCELLED'}
        try:
            with open(self.filepath,'x',encoding='utf8') as f:json.dump(r,f,indent=2,ensure_ascii=False,allow_nan=False)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_integrated(bpy.types.Operator):
    bl_idname='meshforge.integrated';bl_label='Auditoría integral (solo lectura)'
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT'
    def execute(self,context):
        k=context.scene.as_pointer();_INTEGRATED.pop(k,None)
        try:
            _INTEGRATED[k]=integrated_run(context)
            context.view_layer.update();nav.capture(context)
        except Exception as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        self.report({'INFO'},str(_INTEGRATED[k]['summary']['module_states']));return {'FINISHED'}
class MF_OT_integrated_export(bpy.types.Operator,ExportHelper):
    bl_idname='meshforge.integrated_export';bl_label='Guardar informe integral';filename_ext='.json'
    def execute(self,context):
        r=_INTEGRATED.get(context.scene.as_pointer())
        if r is None:return {'CANCELLED'}
        context.view_layer.update()
        reason=nav.status(context)
        if reason:self.report({'ERROR'},reason);return {'CANCELLED'}
        try:
            data=json.dumps(r,indent=2,ensure_ascii=False,allow_nan=False)
            with open(self.filepath,'x',encoding='utf8') as f:f.write(data)
        except (OSError,ValueError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}
        return {'FINISHED'}
class MF_OT_locate(bpy.types.Operator):
    bl_idname='meshforge.locate';bl_label='Localizar hallazgo geométrico'
    issue:IntProperty(min=0)
    elements:BoolProperty(default=True)
    @classmethod
    def poll(cls,context):return context.mode=='OBJECT'
    def execute(self,context):
        r=_INTEGRATED.get(context.scene.as_pointer())
        if r is None:return {'CANCELLED'}
        try:n=nav.locate(context,r,self.issue,self.elements)
        except (ValueError,KeyError,IndexError,RuntimeError) as e:self.report({'WARNING'},str(e));return {'CANCELLED'}
        self.report({'INFO'},f'{n} elementos seleccionados' if self.elements else 'Objeto seleccionado')
        return {'FINISHED'}

def _section_header(layout,scene,key,label):
    prop='mf_show_'+key
    opened=getattr(scene,prop)
    layout.prop(scene,prop,text=label,emboss=False,icon='TRIA_DOWN' if opened else 'TRIA_RIGHT')
    return opened

class MF_PT_panel(bpy.types.Panel):
    bl_label='Mesh Forge | Auditoría'; bl_idname='MF_PT_panel'; bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Mesh Forge'
    def draw(self,context):
        l=self.layout;s=context.scene
        l.label(text='v1.0 RC6 Public • Auditoría integral',icon='LOCKED')
        l.operator('meshforge.integrated')
        l.label(text='GLB (opcional)')
        l.prop(s,'mf_integrated_glb',text='');r=_INTEGRATED.get(s.as_pointer())
        if r:
            b=l.box();reason=nav.status(context)
            b.label(text='Informe histórico / desactualizado' if reason else 'Último escaneo; no es certificación',icon='ERROR' if reason else 'INFO')
            if reason:b.label(text=reason)
            for n,m in r['modules'].items():b.label(text=f"{n}: {m['status']}")
            row=b.row();row.enabled=not reason;row.operator('meshforge.integrated_export')
            b.prop(s,'mf_find_module');b.prop(s,'mf_find_severity');b.prop(s,'mf_find_page')
            findings=[x for x in r['findings'] if (s.mf_find_module=='ALL' or x['module']==s.mf_find_module) and (s.mf_find_severity=='ALL' or x['severity']==s.mf_find_severity)]
            geo=r['modules'].get('geometry',{}).get('report',{}).get('issues',[])
            b.label(text=f'{len(findings)} grupos • 10 por página')
            start=(s.mf_find_page-1)*10
            if start>=len(findings) and findings:b.label(text='Página sin resultados; reducir número')
            for x in findings[start:start+10]:
                q=b.box();q.label(text=f"{x['severity']}: {x['code']} ({x['count']})");q.label(text=f"{x['module']} / {x['target']}")
                if x['module']=='geometry':
                    matches=[i for i,g in enumerate(geo) if g['object']==x['target'] and g['code']==x['code']]
                    if len(matches)==1 and x['target']!='(scope)':
                        i=matches[0];g=geo[i];row=q.row();row.enabled=not reason
                        op=row.operator('meshforge.locate',text='Objeto');op.issue=i;op.elements=False
                        if g.get('domain') in ('vertex','edge','polygon','loop_triangle') and g.get('indices'):
                            op=row.operator('meshforge.locate',text='Elementos');op.issue=i;op.elements=True
                            q.label(text=f"Hasta {len(g['indices'])} índices guardados")
        if _section_header(l,s,'geometry','Geometría'):
            section=l.box().column()
            section.prop(s,'mf_selected');section.prop(s,'mf_distance');section.prop(s,'mf_budget');section.prop(s,'mf_ground')
            section.operator('meshforge.scan',icon='VIEWZOOM');r=_CACHE.get(s.as_pointer())
            if r:
                q=r['summary'];b=section.box();b.label(text=f"{q['mesh_objects']} mallas / {q['triangles']} tris");b.label(text=f"{q['used_materials']} materiales / {q['used_material_slots']} slots usados")
                n=len(r['issues'])
                b.label(text=f"{n} grupos de hallazgos" if n else ('Sin hallazgos en este escaneo' if q['mesh_objects'] else 'Sin mallas analizadas'))
                section.operator('meshforge.export',icon='EXPORT')
                for item in r['issues'][:30]:
                    b=section.box();b.label(text=f"{item['severity']}: {item['code']} ({item['count']})"); b.label(text=item['object']); op=b.operator('meshforge.focus',text='Seleccionar');op.target=item['object']
                if len(r['issues'])>30:section.label(text='Resto de hallazgos en JSON')
        if _section_header(l,s,'cleaner','Corrección conservadora'):
            section=l.box().column()
            section.operator('meshforge.repair_copy');section.operator('meshforge.clean_slots_copy');section.operator('meshforge.consolidate_slots_copy');section.operator('meshforge.clean_zero_faces_copy');section.label(text='Solo malla estática; copia oculta');section.prop(s,'mf_validator');section.operator('meshforge.khronos')
        if _section_header(l,s,'style','Materiales y estilo'):
            section=l.box().column()
            section.prop(s,'mf_profile');section.prop(s,'mf_palette');section.prop(s,'mf_palette_tol');section.prop(s,'mf_flat');section.prop(s,'mf_style_custom');section.operator('meshforge.profile_seed')
            if s.mf_style_custom:
                for k in ('mf_min_roughness','mf_max_metallic','mf_max_texture','mf_max_slots'):section.prop(s,k)
            section.operator('meshforge.profile_save');section.operator('meshforge.profile_load');section.operator('meshforge.style')
            r=_STYLE.get(s.as_pointer())
            if r:
                b=section.box();b.label(text=f"{r['summary']['materials']} materiales / {r['summary']['images']} imágenes");b.label(text=f"{len(r['issues'])} hallazgos (último escaneo)");b.operator('meshforge.style_export')
                for item in r['issues'][:20]:
                    b=section.box();b.label(text=item['code']);b.label(text=item['target'])
        if _section_header(l,s,'contact','Contactos (solo selección)'):
            section=l.box().column()
            section.prop(s,'mf_contact_mode');section.prop(s,'mf_contact_tol')
            if s.mf_contact_mode=='GROUND':section.prop(s,'mf_contact_plane')
            section.prop(s,'mf_contact_range')
            if s.mf_contact_range:
                section.prop(s,'mf_contact_start');section.prop(s,'mf_contact_end');section.prop(s,'mf_contact_sub')
            section.operator('meshforge.contact');r=_CONTACT.get(s.as_pointer())
            if r:
                b=section.box();b.label(text=f"{r['summary']['samples']} muestras (última prueba)")
                if r['mode']=='ground':b.label(text=f"Penetración máx.: {r['summary']['worst_penetration_m']*1000:.3f} mm")
                else:b.label(text=f"Muestras con solape BVH: {r['summary']['overlap_samples']}")
                b.label(text='No garantiza ausencia de colisiones');b.operator('meshforge.contact_export')
        if _section_header(l,s,'rig','Rig y deformación'):
            section=l.box().column()
            section.prop(s,'mf_rig_length');section.prop(s,'mf_rig_area');section.label(text='Usa el rango de cuadros de Contact Inspector');section.operator('meshforge.rig');r=_RIG.get(s.as_pointer())
            if r:
                b=section.box();q=r['summary'];b.label(text=f"{q['bones']} huesos / {q['samples']} muestras");b.label(text=f"Cambio máx. longitud: {q['max_length_change_ratio']*100:.3f}%");b.label(text='Área local: indicador, no volumen');b.operator('meshforge.rig_export')
        if _section_header(l,s,'anatomy','Anatomía (un esqueleto)'):
            section=l.box().column()
            section.prop(s,'mf_anatomy_map');section.prop(s,'mf_anatomy_sym');section.label(text='Sin JSON: nombres del Operario B');section.operator('meshforge.anatomy');r=_ANATOMY.get(s.as_pointer())
            if r:
                b=section.box();q=r['summary'];b.label(text=f"{q['samples']} muestras")
                if q['symmetry_status']=='not_evaluated':
                    b.label(text='Simetría no evaluada',icon='INFO')
                    b.label(text='Sin pares de claves _L / _R')
                else:
                    b.label(text=f"Pares comparados: {q['symmetry_pairs_compared']}")
                    b.label(text=f"Alertas de simetría: {q['symmetry_alerts']}")
                b.label(text='Ángulos geométricos, no límites clínicos');b.operator('meshforge.anatomy_export')
        if _section_header(l,s,'optimizer','Optimización RTS (estática)'):
            section=l.box().column()
            section.operator('meshforge.optimize_plan');section.operator('meshforge.group_copy');r=_OPT.get(s.as_pointer())
            if r:
                b=section.box();b.label(text=r['status']);b.label(text=f"Original: {r['before']['meshes']} mallas")
                if 'after' in r:b.label(text=f"Copia: {r['after']['meshes']} mallas")
                b.operator('meshforge.opt_export')
        if _section_header(l,s,'export','Exportación GLB'):
            section=l.box().column()
            section.prop(s,'mf_glb_baseline');section.prop(s,'mf_glb_markers');section.operator('meshforge.glb_audit');r=_GLBS.get(s.as_pointer())
            if r:
                b=section.box();b.label(text=f"{r['summary']['clips']} clips / {r['summary']['skins']} skins / {r['summary']['images']} imágenes")
                b.label(text=f"Khronos: {r['khronos']['status']}; {len(r['issues'])} alertas")
                if 'baseline_comparison' in r:b.label(text='Comparación parcial; consultar JSON')
                b.operator('meshforge.glb_report')
classes=(MF_OT_zero_faces,MF_OT_consolidate_slots,MF_OT_clean_slots,MF_OT_profile_seed,MF_OT_profile_save,MF_OT_profile_load,MF_OT_locate,MF_OT_integrated,MF_OT_integrated_export,MF_OT_glb_audit,MF_OT_glb_report,MF_OT_optimize,MF_OT_group_copy,MF_OT_opt_export,MF_OT_anatomy,MF_OT_anatomy_export,MF_OT_rig,MF_OT_rig_export,MF_OT_contact,MF_OT_contact_export,MF_OT_style,MF_OT_style_export,MF_OT_scan,MF_OT_export,MF_OT_focus,MF_OT_khronos,MF_OT_repair,MF_PT_panel)
props={'mf_selected':BoolProperty(name='Solo selección',default=True),'mf_distance':FloatProperty(name='Distancia cercana (m)',default=.00001,min=0,precision=6),'mf_budget':IntProperty(name='Presupuesto tris (0 = sin límite)',default=0,min=0),'mf_ground':BoolProperty(name='Revisar suelo Z=0 (pose actual)',default=False),'mf_validator':StringProperty(name='Ejecutable Khronos',subtype='FILE_PATH')}
props.update({'mf_profile':EnumProperty(name='Perfil',items=[(k,k.title(),'Umbrales orientativos') for k in PROFILES],default='CUSTOM'),'mf_palette':StringProperty(name='Paleta HEX sRGB'),'mf_palette_tol':IntProperty(name='Tolerancia RGB8',min=0,max=255,default=0),'mf_flat':BoolProperty(name='Revisar caras suaves',default=False)})
props.update({'mf_contact_mode':EnumProperty(name='Modo',items=[('GROUND','Suelo','Plano Z mundial'),('PAIR','Par de superficies','Dos mallas seleccionadas')],default='GROUND'),'mf_contact_tol':FloatProperty(name='Tolerancia (m)',default=.002,min=0,precision=5),'mf_contact_plane':FloatProperty(name='Altura plano Z (m)',default=0,precision=5),'mf_contact_range':BoolProperty(name='Rango de cuadros',default=False),'mf_contact_start':IntProperty(name='Desde',default=1),'mf_contact_end':IntProperty(name='Hasta',default=60),'mf_contact_sub':IntProperty(name='Muestras por cuadro',default=2,min=1,max=8)})
props.update({'mf_rig_length':FloatProperty(name='Tolerancia longitud (ratio)',default=.01,min=0),'mf_rig_area':FloatProperty(name='Tolerancia área (ratio)',default=.25,min=0)})
props.update({'mf_anatomy_map':StringProperty(name='Mapa anatómico JSON (opcional)',subtype='FILE_PATH'),'mf_anatomy_sym':FloatProperty(name='Tolerancia simetría (ratio)',default=.05,min=0)})
props.update({'mf_glb_baseline':StringProperty(name='GLB referencia opcional',subtype='FILE_PATH'),'mf_glb_markers':StringProperty(name='Marcadores (coma)')})
props.update({'mf_integrated_glb':StringProperty(name='GLB candidato opcional',subtype='FILE_PATH')})
props.update({'mf_find_module':EnumProperty(name='Módulo',items=[('ALL','Todos','')]+[(k,k.title(),'') for k in ('geometry','style','contact','rig','anatomy','optimizer','export')],default='ALL'),'mf_find_severity':EnumProperty(name='Gravedad',items=[('ALL','Todas','')]+[(k,k.title(),'') for k in ('error','warning','review','info')],default='ALL'),'mf_find_page':IntProperty(name='Página',default=1,min=1)})
props.update({'mf_style_custom':BoolProperty(name='Personalizar umbrales',default=False),'mf_min_roughness':FloatProperty(name='Rugosidad mínima',min=0,max=1,default=0),'mf_max_metallic':FloatProperty(name='Metalicidad máxima',min=0,max=1,default=1),'mf_max_texture':IntProperty(name='Máximo tamaño textura (0 = libre)',min=0,max=32768,default=0),'mf_max_slots':IntProperty(name='Máximo materiales (0 = libre)',min=0,max=32768,default=0)})
props.update({'mf_show_geometry':BoolProperty(name='Geometría',default=True), 'mf_show_cleaner':BoolProperty(name='Corrección conservadora',default=False), 'mf_show_style':BoolProperty(name='Materiales y estilo',default=False), 'mf_show_contact':BoolProperty(name='Contactos (solo selección)',default=False), 'mf_show_rig':BoolProperty(name='Rig y deformación',default=False), 'mf_show_anatomy':BoolProperty(name='Anatomía (un esqueleto)',default=False), 'mf_show_optimizer':BoolProperty(name='Optimización RTS (estática)',default=False), 'mf_show_export':BoolProperty(name='Exportación GLB',default=False)})
def register():
    for c in classes:bpy.utils.register_class(c)
    for k,v in props.items():setattr(bpy.types.Scene,k,v)
    nav.register()
def unregister():
    nav.unregister()
    _INTEGRATED.clear();_GLBS.clear();_OPT.clear();_CACHE.clear();_STYLE.clear();_CONTACT.clear();_RIG.clear();_ANATOMY.clear()
    for k in props:delattr(bpy.types.Scene,k)
    for c in reversed(classes):bpy.utils.unregister_class(c)
