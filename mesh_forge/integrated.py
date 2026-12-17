"""Read-only orchestration. A completed module is not a certification."""
import json, time
from collections import Counter
import bpy
from .core import audit
from .style import audit_style
from .profiles import overrides
from .contact import audit_ground, audit_pair, _scope
from .rig import audit_rig
from .anatomy import audit_anatomy, PRESET
from .optimizer import plan
from .export_audit import inspect, compare


def run(context):
    if context.mode != 'OBJECT': raise ValueError('Usar modo Objeto')
    s=context.scene
    obs=list(context.selected_objects if s.mf_selected else context.view_layer.objects)
    meshes=_scope(obs)
    rigs=sorted({o for o in obs if o.type=='ARMATURE'} | {m.object for o in meshes for m in o.modifiers if m.type=='ARMATURE' and m.object and m.object.type=='ARMATURE'},key=lambda o:o.name)
    modules={}; findings=[]
    def flag(module,code,target='',severity='review',count=1):
        findings.append(dict(module=module,code=code,target=target,severity=severity,count=count))
    def skip(name,reason): modules[name]=dict(status='skipped',reason=reason)
    def execute(name,fn,collect):
        t=time.monotonic()
        try:
            r=fn(); json.dumps(r,allow_nan=False)
            start=len(findings)
            try: collect(r)
            except Exception:
                del findings[start:];raise
            modules[name]=dict(status='completed',seconds=round(time.monotonic()-t,4),report=r)
        except Exception as e:
            modules[name]=dict(status='failed',reason=f'{type(e).__name__}: {e}',seconds=round(time.monotonic()-t,4))
    def issues(name,r):
        for x in r.get('issues',[]):flag(name,x['code'],x.get('object',x.get('target','')),x.get('severity','review'),x.get('count',1))
    kw=dict(scene=s,subsamples=s.mf_contact_sub)
    if s.mf_contact_range: kw.update(start=s.mf_contact_start,end=s.mf_contact_end)
    if meshes:
        execute('geometry',lambda:audit(obs,s.unit_settings.scale_length,s.mf_distance,tri_budget=s.mf_budget,ground=False),lambda r:issues('geometry',r))
        execute('style',lambda:audit_style(meshes,s.mf_profile,s.mf_palette,s.mf_palette_tol,overrides(s)),lambda r:issues('style',r))
        def contact_results(r):
            q=r['summary']
            for key in ('samples_with_below_tolerance','overlap_samples','inconclusive_count'):
                if q.get(key): flag('contact',key,count=q[key])
        if s.mf_contact_mode=='GROUND':
            execute('contact',lambda:audit_ground(meshes,plane_m=s.mf_contact_plane,tolerance_m=s.mf_contact_tol,**kw),contact_results)
        elif len(meshes)==2: execute('contact',lambda:audit_pair(*meshes,tolerance_m=s.mf_contact_tol,**kw),contact_results)
        else: skip('contact','El modo par requiere exactamente dos mallas')
    else:
        for n in ('geometry','style','contact'):skip(n,'Sin mallas en el alcance')
    if rigs:
        def rig_results(r):
            issues('rig',r)
            for k in ('samples_with_length_alerts','samples_with_area_alerts','inconclusive_mesh_samples'):
                if r['summary'].get(k):flag('rig',k,count=r['summary'][k])
            for k in ('scale_alerts','invalid_bones'):
                n=sum(len(x[k]) for f in r['frames'] for x in f['rigs'])
                if n:flag('rig',k,count=n)
        execute('rig',lambda:audit_rig(obs,length_tol=s.mf_rig_length,area_tol=s.mf_rig_area,**kw),rig_results)
    else: skip('rig','Sin esqueleto vinculado o seleccionado')
    if len(rigs)!=1:skip('anatomy','Requiere un solo esqueleto')
    elif not s.mf_anatomy_map and not all(b in rigs[0].data.bones for seq in PRESET.values() for b in seq):skip('anatomy','Mapa anatómico explícito necesario')
    else:
        def anatomy_run():
            cfg={}
            if s.mf_anatomy_map:
                with open(bpy.path.abspath(s.mf_anatomy_map),encoding='utf8') as f:cfg=json.load(f)
                if not isinstance(cfg,dict) or 'mapping' not in cfg:raise ValueError('JSON requiere mapping')
            return audit_anatomy(rigs[0],mapping=cfg.get('mapping'),bend_limits=cfg.get('bend_limits'),symmetry_tol=s.mf_anatomy_sym,**kw)
        def anatomy_results(r):
            for x in r['symmetry']:
                if x['alert']:flag('anatomy','SYMMETRY',x['left'])
            for k,x in r['summary']['chains'].items():
                if x['samples_outside_user_limits']:flag('anatomy','USER_BEND_LIMIT',k,count=x['samples_outside_user_limits'])
        execute('anatomy',anatomy_run,anatomy_results)
    if len(meshes)>=2:
        execute('optimizer',lambda:plan(meshes),lambda r:flag('optimizer','GROUPING_BLOCKED',severity='info') if r['status']=='blocked' else None)
    else:skip('optimizer','Requiere dos o más mallas')
    skip('cleaner','Auditoría no destructiva: ninguna reparación ejecutada')
    if s.mf_integrated_glb:
        def export_run():
            exe=bpy.path.abspath(s.mf_validator) if s.mf_validator else None
            markers=[x.strip() for x in s.mf_glb_markers.split(',') if x.strip()]
            r=inspect(bpy.path.abspath(s.mf_integrated_glb),exe,markers)
            if s.mf_glb_baseline:r['baseline_comparison']=compare(inspect(bpy.path.abspath(s.mf_glb_baseline),exe,markers),r)
            return r
        def export_results(r):
            issues('export',r);k=r['khronos']
            if k['status']!='completed':flag('export','KHRONOS_'+k['status'].upper())
            for x in ('errors','warnings'):
                if k.get(x):flag('export','KHRONOS_'+x.upper(),severity='error' if x=='errors' else 'warning',count=k[x])
            c=r.get('baseline_comparison',{})
            for x in ('images_exact','skins_exact','clips_exact','marker_local_lineage_exact'):
                if c.get(x) is False:flag('export','BASELINE_'+x.upper())
            if c.get('comparison_inconclusive'):flag('export','BASELINE_INCONCLUSIVE')
        execute('export',export_run,export_results)
    else:skip('export','No se especificó un GLB')
    return dict(schema='mesh-forge/integrated/0.9',scope=dict(scene=s.name,selected_only=s.mf_selected,objects=[o.name for o in obs],meshes=[o.name for o in meshes],rigs=[o.name for o in rigs],frame=s.frame_current,subframe=s.frame_subframe),modules=modules,findings=findings,summary=dict(module_states=dict(Counter(m['status'] for m in modules.values())),finding_groups=dict(Counter(x['severity'] for x in findings))),limitations=['Snapshot; rerun after changes. Completed means executed, not approved. Skipped/failed modules not evaluated.','Rig can include linked meshes outside initial selection. Animation sampling evaluates the active scene only.','No repairs, grouping or file exports performed by this audit. No visual or engine performance certification.','Ground test uses global plane, not terrain. Review findings may be intentional.'])
