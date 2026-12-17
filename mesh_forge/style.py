"""Read-only style inspection. Unknown shaders are never presumed equivalent."""
import bpy, os, re, math, collections

PROFILES={
 'CUSTOM':dict(min_roughness=0,max_metallic=1,max_texture=0,flat=False,max_slots=0),
 'CHARACTER':dict(min_roughness=.65,max_metallic=.15,max_texture=1024,flat=False,max_slots=16),
 'PROP':dict(min_roughness=.65,max_metallic=.2,max_texture=1024,flat=False,max_slots=4),
 'BUILDING':dict(min_roughness=.5,max_metallic=.5,max_texture=2048,flat=False,max_slots=8),
 'VEHICLE':dict(min_roughness=.45,max_metallic=.8,max_texture=2048,flat=False,max_slots=8),
}
def srgb(x):
    x=max(0,min(1,x));return 12.92*x if x<=.0031308 else 1.055*x**(1/2.4)-.055

def rgb8(c):return tuple(round(srgb(x)*255) for x in c[:3])
def hexcolor(c):return '#%02X%02X%02X'%rgb8(c)
def parse_palette(s):
    tokens=[x for x in re.split(r'[\s,;]+',s.strip()) if x]
    if any(not re.fullmatch(r'#?[0-9a-fA-F]{6}',x) for x in tokens):raise ValueError('Paleta: usar #RRGGBB separados por espacios o comas')
    return sorted(set(tuple(bytes.fromhex(x.lstrip('#'))) for x in tokens))

def audit_style(objects,profile='CUSTOM',palette='',palette_tol=0,overrides=None):
    settings=dict(PROFILES[profile]); settings.update(overrides or {})
    colors=parse_palette(palette); issues=[]; rows=[]; uses=collections.defaultdict(list); smooth=[]; images={}; signatures=collections.defaultdict(list)
    def issue(code,target,**kw):issues.append(dict(code=code,target=target,severity='review',**kw))
    shapes={p.custom_shape for a in bpy.context.scene.objects if a.type=='ARMATURE' for p in a.pose.bones if p.custom_shape}
    for o in objects:
        if o.type!='MESH' or o in shapes:continue
        slots={p.material_index for p in o.data.polygons}
        n=sum(p.use_smooth for p in o.data.polygons)
        smooth.append(dict(object=o.name,faces=len(o.data.polygons),smooth_faces=n,custom_normals=o.data.has_custom_normals))
        if settings['flat'] and n:issue('SMOOTH_FACE_REVIEW',o.name,count=n)
        for i in slots:
            if i<len(o.material_slots) and o.material_slots[i].material:uses[o.material_slots[i].material].append(o.name)
    if settings['max_slots'] and len(uses)>settings['max_slots']:issue('MATERIAL_BUDGET','scope',count=len(uses),limit=settings['max_slots'])
    for m,obs in sorted(uses.items(),key=lambda x:x[0].name):
        row=dict(name=m.name,objects=sorted(set(obs)),shader='unknown',values={},image_nodes=[])
        nt=m.node_tree if m.use_nodes else None
        outputs=[n for n in nt.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output] if nt else []
        bs=None
        if len(outputs)==1:
            links=outputs[0].inputs['Surface'].links
            if len(links)==1 and links[0].from_node.type=='BSDF_PRINCIPLED' and not links[0].from_node.mute:bs=links[0].from_node
        if bs:
            row['shader']='direct_principled'
            for k in ('Base Color','Roughness','Metallic','Alpha'):
                s=bs.inputs[k];val=s.default_value
                row['values'][k]=dict(linked=bool(s.is_linked),value=None if s.is_linked else (list(val) if k=='Base Color' else float(val)))
            v=row['values']; c=v['Base Color']['value']
            if c is not None:
                row['base_color_srgb']=hexcolor(c)
                if colors:
                    d=min(max(abs(a-b) for a,b in zip(rgb8(c),q)) for q in colors)
                    if d>palette_tol:issue('BASE_COLOR_OUTSIDE_PALETTE',m.name,color=hexcolor(c),distance_rgb8_max_channel=d)
            elif colors:issue('PALETTE_NOT_EVALUATED_LINKED',m.name)
            for key,op,lim in [('Roughness','min',settings['min_roughness']),('Metallic','max',settings['max_metallic'])]:
                x=v[key]['value']
                if x is None:issue('LINKED_PARAMETER_NOT_EVALUATED',m.name,parameter=key)
                elif (x<lim if op=='min' else x>lim):issue('ROUGHNESS_BELOW_PROFILE' if op=='min' else 'METALLIC_ABOVE_PROFILE',m.name,value=x,limit=lim)
            # Candidate comparison only, no proof of full material equivalence.
            if len(nt.nodes)==2 and not any(s.is_linked for s in bs.inputs) and not m.animation_data and not nt.animation_data:
                sig=[]
                for s in bs.inputs:
                    x=getattr(s,'default_value',None)
                    sig.append((s.identifier,tuple(x) if hasattr(x,'__len__') and not isinstance(x,str) else x))
                signatures[repr((sig,m.use_backface_culling,m.surface_render_method,bs.distribution,bs.subsurface_method))].append(m.name)
        else:issue('SHADER_NOT_EVALUATED',m.name)
        if nt:
            # Follow linked nodes from active outputs; nested groups deliberately not resolved.
            seen=set();stack=list(outputs)
            while stack:
                n=stack.pop()
                if n in seen:continue
                seen.add(n)
                for s in n.inputs:
                    stack.extend(l.from_node for l in s.links)
            if any(n.type=='GROUP' for n in seen):issue('NODE_GROUP_NOT_EXPANDED',m.name)
            for n in nt.nodes:
                if n.type!='TEX_IMAGE':continue
                im=n.image; active=n in seen
                row['image_nodes'].append(dict(node=n.name,image=im.name if im else None,reachable=active))
                if not active:continue
                if not im:issue('IMAGE_NODE_EMPTY',m.name,node=n.name);continue
                if im.name in images:continue
                w,h=map(int,im.size); packed=bool(im.packed_file);source=im.source
                rec=dict(name=im.name,width=w,height=h,source=source,packed=packed,colorspace=im.colorspace_settings.name,rgba8_base_bytes=w*h*4)
                images[im.name]=rec
                if source=='FILE' and not packed and not os.path.isfile(bpy.path.abspath(im.filepath,library=im.library)):issue('EXTERNAL_IMAGE_NOT_FOUND',im.name)
                if not w or not h:issue('IMAGE_DIMENSIONS_UNKNOWN',im.name)
                if settings['max_texture'] and max(w,h)>settings['max_texture']:issue('TEXTURE_ABOVE_PROFILE',im.name,size=[w,h],limit=settings['max_texture'])
                if source not in ('FILE','GENERATED'):issue('IMAGE_SOURCE_NOT_FULLY_EVALUATED',im.name,source=source)
        rows.append(row)
    for group in signatures.values():
        if len(group)>1:issue('SIMILAR_CONSTANT_SHADER_CANDIDATES','scope',materials=group)
    return dict(schema='mesh-forge/style/0.3',profile=profile,settings=settings,palette_srgb8=[list(c) for c in colors],palette_tolerance=palette_tol,summary=dict(materials=len(rows),images=len(images),issue_groups=len(issues),smooth_faces=sum(x['smooth_faces'] for x in smooth),faces=sum(x['faces'] for x in smooth)),materials=rows,images=list(images.values()),shading=smooth,issues=issues)
