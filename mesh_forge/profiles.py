"""Portable, validated style profiles. No executable data or external links."""
import json, math
from pathlib import Path
from .style import PROFILES, parse_palette
SCHEMA='mesh-forge/profile/1'
FIELDS={'mf_profile':('enum',0,0),'mf_palette':('palette',0,0),'mf_palette_tol':('int',0,255),'mf_flat':('bool',0,0),'mf_budget':('int',0,2147483647),'mf_style_custom':('bool',0,0),'mf_min_roughness':('float',0,1),'mf_max_metallic':('float',0,1),'mf_max_texture':('int',0,32768),'mf_max_slots':('int',0,32768)}

def validate(data):
    if not isinstance(data,dict) or set(data)!={'schema','settings'} or data['schema']!=SCHEMA:raise ValueError('Esquema de perfil incompatible')
    values=data['settings']
    if not isinstance(values,dict) or set(values)!=set(FIELDS):raise ValueError('Campos de perfil incompletos o desconocidos')
    for k,(typ,lo,hi) in FIELDS.items():
        v=values[k]
        ok=False
        if typ=='enum':ok=isinstance(v,str) and v in PROFILES
        elif typ=='palette':
            ok=isinstance(v,str) and len(v)<=65536
            if ok:parse_palette(v)
        elif typ=='bool':ok=type(v) is bool
        elif typ=='int':ok=type(v) is int and lo<=v<=hi
        elif typ=='float':ok=type(v) in (int,float) and lo<=v<=hi and math.isfinite(v)
        if not ok:raise ValueError('Valor de perfil inválido: '+k)
    return dict(values)

def snapshot(scene):return {'schema':SCHEMA,'settings':{k:getattr(scene,k) for k in FIELDS}}
def overrides(scene):
    r={'flat':scene.mf_flat}
    if scene.mf_style_custom:r.update(min_roughness=scene.mf_min_roughness,max_metallic=scene.mf_max_metallic,max_texture=scene.mf_max_texture,max_slots=scene.mf_max_slots)
    return r

def seed(scene):
    p=PROFILES[scene.mf_profile]
    for k in ('min_roughness','max_metallic','max_texture','max_slots'):setattr(scene,'mf_'+k,p[k])
    scene.mf_style_custom=True

def save(scene,path):
    data=snapshot(scene);validate(data)
    with open(path,'x',encoding='utf8') as f:json.dump(data,f,indent=2,ensure_ascii=False,allow_nan=False)

def load(scene,path):
    with open(path,'rb') as f:raw=f.read(131073)
    if len(raw)>131072:raise ValueError('Perfil demasiado grande')
    values=validate(json.loads(raw.decode('utf8')))
    before=snapshot(scene)['settings']
    try:
        for k,v in values.items():setattr(scene,k,v)
    except Exception:
        for k,v in before.items():setattr(scene,k,v)
        raise
    return snapshot(scene)
