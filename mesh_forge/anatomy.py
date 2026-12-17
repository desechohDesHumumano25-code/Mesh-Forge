"""Explicit joint-center mapping and unsigned geometric bend; no medical inference."""
import math
import bpy
from .contact import _frames, _run, _positive
PRESET={k+'_'+s:[b+'.'+s for b in bones] for s in ('L','R') for k,bones in [('arm',('upperarm','forearm','hand')),('leg',('thigh','shin','foot'))]}

def _measure(points):
    a,b,c=points;u=b-a;v=c-b; x=u.length;y=v.length
    if not all(math.isfinite(q) and q>1e-9 for q in (x,y)):raise ValueError('Centros articulares coincidentes o inválidos')
    return dict(proximal_m=x,distal_m=y,distal_proximal_ratio=y/x,unsigned_bend_deg=math.degrees(math.acos(max(-1.,min(1.,u.dot(v)/(x*y))))))

def audit_anatomy(rig,mapping=None,scene=None,start=None,end=None,subsamples=1,symmetry_tol=.05,bend_limits=None):
    scene=scene or bpy.context.scene
    if scene!=bpy.context.scene or rig.type!='ARMATURE' or rig.name not in bpy.context.view_layer.objects:raise ValueError('Seleccionar un esqueleto en la escena activa')
    scale=scene.unit_settings.scale_length;_positive(scale,'Escala',False);_positive(symmetry_tol,'Simetría')
    mapping=PRESET if mapping is None else mapping; bend_limits={} if bend_limits is None else bend_limits
    if not isinstance(mapping,dict) or not mapping or len(mapping)>64:raise ValueError('Mapa debe contener de 1 a 64 cadenas')
    for name,seq in mapping.items():
        if not isinstance(name,str) or not isinstance(seq,(list,tuple)) or len(seq)!=3 or not all(isinstance(b,str) for b in seq) or len(set(seq))!=3:raise ValueError('Cada cadena necesita tres huesos distintos')
        if any(b not in rig.data.bones for b in seq):raise ValueError(f'{name}: faltan huesos: '+', '.join(b for b in seq if b not in rig.data.bones))
        for a,b in zip(seq,seq[1:]):
            p=rig.data.bones[b].parent
            while p and p.name!=a:p=p.parent
            if p is None:raise ValueError(f'{name}: {a} no es ancestro de {b}')
    if not isinstance(bend_limits,dict) or set(bend_limits)-set(mapping):raise ValueError('Límites para cadenas inexistentes')
    for name,lim in bend_limits.items():
        if not isinstance(lim,(list,tuple)) or len(lim)!=2 or not all(isinstance(v,(float,int)) and math.isfinite(v) for v in lim) or not 0<=lim[0]<=lim[1]<=180:raise ValueError(f'{name}: rango geométrico inválido')
    bpy.context.view_layer.update();world=rig.matrix_world.copy();rest={};sym=[]
    for name,seq in mapping.items():
        r=_measure([world@rig.data.bones[b].head_local*scale for b in seq]);r['bones']=list(seq)
        rest[name]=r
    symmetry_pairs_compared=0
    for name in rest:
        if not name.endswith('_L') or name[:-2]+'_R' not in rest:continue
        other=name[:-2]+'_R';a,b=rest[name],rest[other]
        symmetry_pairs_compared+=1
        for field in ('proximal_m','distal_m'):
            delta=abs(a[field]-b[field])/((a[field]+b[field])/2);sym.append(dict(left=name,right=other,segment=field,relative_difference=delta,alert=delta>symmetry_tol))
    def each(f,deps):
        ev=rig.evaluated_get(deps);rows={}
        for name,seq in mapping.items():
            r=_measure([ev.matrix_world@ev.pose.bones[b].head*scale for b in seq]);lim=bend_limits.get(name)
            r['user_limit_alert']=not lim[0]<=r['unsigned_bend_deg']<=lim[1] if lim else None;rows[name]=r
        return dict(frame=f,chains=rows)
    frames=_run(scene,_frames(scene,start,end,subsamples),each)
    summary={name:dict(min_bend_deg=min(f['chains'][name]['unsigned_bend_deg'] for f in frames),max_bend_deg=max(f['chains'][name]['unsigned_bend_deg'] for f in frames),samples_outside_user_limits=sum(f['chains'][name]['user_limit_alert'] is True for f in frames) if name in bend_limits else None) for name in mapping}
    return dict(schema='mesh-forge/anatomy/0.6',rig=rig.name,rest=rest,symmetry=sym,frames=frames,summary=dict(samples=len(frames),chains=summary,symmetry_status='evaluated' if symmetry_pairs_compared else 'not_evaluated',symmetry_pairs_compared=symmetry_pairs_compared,symmetry_alerts=sum(r['alert'] for r in sym)),settings=dict(symmetry_tolerance=symmetry_tol,user_unsigned_bend_limits=bend_limits),reference=dict(status='not_bundled'),limitations=['Explicitly mapped bone heads are proxies for joint centers; verify mapping visually.','Unsigned angle between consecutive segment vectors; not a signed anatomical joint angle, no twist, hyperextension or multi-axis decomposition.','This edition reports geometric measurements only; no OpenSim reference catalog is bundled.','No automatic anatomical pass/fail, no dynamic OpenSim simulation, no mesh repair.','World-space measured at sampled frames; rig or object scaling can affect results.'])
