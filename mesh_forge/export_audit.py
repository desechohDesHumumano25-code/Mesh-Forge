"""Read-only GLB 2.0 inventory and baseline checks. Not a spec validator."""
import hashlib, json, math, struct, subprocess
from pathlib import Path
from collections import Counter


def sha(data): return hashlib.sha256(data).hexdigest()


def _strict_object(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ValueError('Clave JSON duplicada: '+k)
        result[k]=v
    return result


def _finite_float(value):
    x=float(value)
    if not math.isfinite(x): raise ValueError('Número JSON no finito')
    return x


def parse(path):
    p=Path(path)
    if p.stat().st_size > 256*1024*1024: raise ValueError('GLB supera límite experimental de 256 MiB')
    raw=p.read_bytes()
    if len(raw)<20 or struct.unpack_from('<4sII',raw)!=(b'glTF',2,len(raw)): raise ValueError('Cabecera GLB inválida')
    chunks=[]; pos=12
    while pos<len(raw):
        if pos+8>len(raw): raise ValueError('Cabecera de chunk truncada')
        n,t=struct.unpack_from('<II',raw,pos);pos+=8
        if n%4 or pos+n>len(raw): raise ValueError('Longitud de chunk inválida')
        chunks.append((t,raw[pos:pos+n]));pos+=n
    if not chunks or chunks[0][0]!=0x4e4f534a or sum(t==0x4e4f534a for t,_ in chunks)!=1: raise ValueError('Chunk JSON inválido')
    bins=[b for t,b in chunks if t==0x004e4942]
    if len(bins)>1 or (bins and chunks[1][0]!=0x004e4942): raise ValueError('Chunk BIN inválido')
    d=json.loads(chunks[0][1].decode('utf8'),object_pairs_hook=_strict_object,parse_float=_finite_float,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('JSON no finito')))
    if not isinstance(d,dict) or not isinstance(d.get('asset'),dict) or d['asset'].get('version')!='2.0': raise ValueError('Versión de asset no soportada')
    return d,bins[0] if bins else b'',sha(raw)


def inspect(path, validator=None, markers=()):
    d,binbuf,digest=parse(path)
    issues=[]
    def flag(code,detail): issues.append({'code':code,'detail':str(detail)})
    def arr(key):
        a=d.get(key,[])
        if not isinstance(a,list) or any(not isinstance(x,dict) for x in a): raise ValueError('Lista inválida: '+key)
        return a
    def at(a,i):
        if type(i) is not int or not 0<=i<len(a): raise ValueError('Índice inválido: '+str(i))
        return a[i]
    nodes=arr('nodes'); meshes=arr('meshes'); acc=arr('accessors'); views=arr('bufferViews'); buffers=arr('buffers')
    external=[]
    for key in ('buffers','images'):
        for i,x in enumerate(arr(key)):
            uri=x.get('uri')
            if uri is not None and (not isinstance(uri,str) or not uri.startswith('data:')): external.append(f'{key}[{i}]')
    if external: flag('EXTERNAL_RESOURCES',external)
    if d.get('extensionsRequired'): flag('REQUIRED_EXTENSIONS_REVIEW',d['extensionsRequired'])
    for b in buffers:
        if type(b.get('byteLength')) is not int or b['byteLength']<1: raise ValueError('Longitud de buffer inválida')
    if buffers and 'uri' not in buffers[0]:
        length=buffers[0].get('byteLength',-1)
        if type(length) is not int or length<0 or not length<=len(binbuf)<=length+3: raise ValueError('BIN fuera de longitud declarada')
    def view(i):
        v=at(views,i); b=at(buffers,v['buffer']); start=v.get('byteOffset',0);n=v['byteLength']
        if type(start) is not int or type(n) is not int or start<0 or n<0 or start+n>b['byteLength']: raise ValueError('bufferView fuera de buffer')
        if v['buffer']!=0 or 'uri' in b: return None
        if start+n>len(binbuf): raise ValueError('bufferView fuera de BIN')
        return binbuf[start:start+n]
    for i in range(len(views)):view(i)
    # Check dense accessor spans, including integer geometry/index accessors.
    # Matrix columns with 1/2-byte components are padded to four bytes.
    component_bytes={5120:1,5121:1,5122:2,5123:2,5125:4,5126:4}
    dimensions={'SCALAR':(1,1),'VEC2':(1,2),'VEC3':(1,3),'VEC4':(1,4),'MAT2':(2,2),'MAT3':(3,3),'MAT4':(4,4)}
    for a in acc:
        n=a.get('count'); ct=a.get('componentType'); kind=a.get('type'); off=a.get('byteOffset',0)
        if type(n) is not int or n<1 or type(ct) is not int or ct not in component_bytes or not isinstance(kind,str) or kind not in dimensions or type(off) is not int or off<0:
            raise ValueError('Descriptor de accessor inválido')
        if 'bufferView' in a:
            v=at(views,a['bufferView']); cols,rows=dimensions[kind]; width=rows*component_bytes[ct]
            pitch=(width+3)//4*4 if cols>1 else width
            stride=v.get('byteStride',cols*pitch); extent=(cols-1)*pitch+width
            if type(stride) is not int or stride<cols*pitch or off+(n-1)*stride+extent>v['byteLength']:
                raise ValueError('Accessor denso fuera de bufferView')
        if 'sparse' in a: flag('SPARSE_ACCESSOR_REVIEW','Requiere Khronos para validar datos sparse')
    def accessor(i):
        a=at(acc,i)
        # Exact bytes for dense FLOAT scalar/vector/quaternion/matrix data; unsupported is explicit.
        sizes={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}
        if a.get('componentType')!=5126 or a.get('type') not in sizes or 'sparse' in a or 'bufferView' not in a:return None
        v=at(views,a['bufferView']);raw=view(a['bufferView']);w=sizes[a['type']]*4;stride=v.get('byteStride',w);start=a.get('byteOffset',0);count=a['count']
        if raw is None:return None
        if any(type(x) is not int for x in (stride,start,count)) or stride<w or start<0 or count<1 or start+(count-1)*stride+w>len(raw):raise ValueError('Accessor fuera de bufferView')
        data=raw[start:start+count*w] if stride==w else b''.join(raw[start+j*stride:start+j*stride+w] for j in range(count))
        if any(not math.isfinite(v[0]) for v in struct.iter_unpack('<f',data)):
            flag('NONFINITE_FLOAT_ACCESSOR',i);return None
        return data
    def named(i):return at(nodes,i).get('name')
    names=[n.get('name') for n in nodes];
    if any(n is not None and not isinstance(n,str) for n in names): raise ValueError('Nombre de nodo inválido')
    name_counts=Counter(names); duplicates={n for n,count in name_counts.items() if n is not None and count>1}
    parents={}
    for i,n in enumerate(nodes):
        for child in n.get('children',[]):
            at(nodes,child)
            if child in parents:flag('MULTIPLE_PARENTS',child)
            parents[child]=i
    def lineage(i):
        seq=[];seen=set()
        while i is not None:
            if i in seen:raise ValueError('Ciclo en nodos')
            seen.add(i);n=at(nodes,i);seq.append({'name':n.get('name'),'matrix':n.get('matrix'),'translation':n.get('translation',[0,0,0]),'rotation':n.get('rotation',[0,0,0,1]),'scale':n.get('scale',[1,1,1])});i=parents.get(i)
        return seq
    for i in range(len(nodes)):lineage(i)
    found={}
    for name in markers:
        if name_counts[name]!=1:flag('MARKER_MISSING_OR_AMBIGUOUS',name)
        else:found[name]=lineage(names.index(name))
    images=[]
    for i,x in enumerate(arr('images')):
        raw=view(x['bufferView']) if 'bufferView' in x else None
        images.append({'name':x.get('name'),'mime':x.get('mimeType'),'sha256':sha(raw) if raw is not None else None,'storage':'BIN' if raw is not None else 'URI/unsupported'})
        if raw is None:flag('IMAGE_NOT_HASHED',i)
    skins=[]
    for s in arr('skins'):
        joint_indices=s['joints'];joints=[named(i) for i in joint_indices];raw=accessor(s['inverseBindMatrices']) if 'inverseBindMatrices' in s else None
        if any(not n or n in duplicates for n in joints):flag('JOINT_NAMES_AMBIGUOUS',joints)
        if 'inverseBindMatrices' in s and raw is None:flag('BIND_DATA_UNSUPPORTED',joints)
        skins.append({'joints':joints,'joint_parents':[named(parents[i]) if i in parents else None for i in joint_indices],'joint_rest_local':[lineage(i)[0] for i in joint_indices],'inverse_bind_sha256':sha(raw) if raw is not None else None})
    clips=[]
    for a in arr('animations'):
        channels=[];times=[]
        for c in a['channels']:
            s=at(a['samplers'],c['sampler']); t=c['target'];i=t.get('node'); name=named(i) if i is not None else None
            inp,out=accessor(s['input']),accessor(s['output']);duration=None
            if inp is not None and at(acc,s['input'])['type']=='SCALAR':
                ts=[x[0] for x in struct.iter_unpack('<f',inp)]
                if all(math.isfinite(x) for x in ts) and all(x<y for x,y in zip(ts,ts[1:])) and ts[0]>=0:times.extend([ts[0],ts[-1]])
                else:flag('ANIMATION_TIME_INVALID',a.get('name'))
            else:flag('ANIMATION_TIME_UNSUPPORTED',a.get('name'))
            if inp is None or out is None or not name or name in duplicates:flag('CHANNEL_COMPARISON_UNSUPPORTED',a.get('name'))
            channels.append({'node':name,'path':t.get('path'),'interpolation':s.get('interpolation','LINEAR'),'input_sha256':sha(inp) if inp is not None else None,'output_sha256':sha(out) if out is not None else None})
        clips.append({'name':a.get('name'),'duration_s':max(times)-min(times) if times else None,'channels':sorted(channels,key=lambda c:json.dumps(c,sort_keys=True))})
    tris=0;prims=0
    for m in meshes:
        for p in m['primitives']:
            prims+=1;n=at(acc,p['indices'])['count'] if 'indices' in p else at(acc,p['attributes']['POSITION'])['count'];mode=p.get('mode',4)
            if mode==4:tris+=n//3
            elif mode in (5,6):tris+=max(0,n-2)
    result={'file':str(path),'sha256':digest,'summary':{'mesh_nodes':sum('mesh' in n for n in nodes),'mesh_definitions':len(meshes),'primitives':prims,'triangles':tris,'materials':len(arr('materials')),'images':len(images),'skins':len(skins),'clips':len(clips)},'images':images,'skins':skins,'clips':clips,'markers':found,'requested_markers':sorted(set(markers)),'issues':issues,'khronos':{'status':'not_run'}}
    if validator and not external and not d.get('extensionsRequired'):
        try:
            # Explicitly configured executable; absolute paths avoid option confusion.
            p=subprocess.run([str(Path(validator).resolve()),'-o',str(Path(path).resolve())],capture_output=True,text=True,timeout=60)
            r=json.loads(p.stdout);i=r['issues'];result['khronos']={'status':'completed' if p.returncode==0 or i['numErrors']>0 else 'failed','returncode':p.returncode,'errors':i['numErrors'],'warnings':i['numWarnings'],'infos':i['numInfos'],'truncated':i.get('truncated',False),'report':r}
        except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as e:result['khronos']={'status':'failed','detail':str(e)}
    elif validator:result['khronos']={'status':'skipped_external_or_required_extensions'}
    return result


def compare(a,b):
    """Byte-equivalent dense animation/bind/image payloads, named markers. Not full model equivalence."""
    def canonical(v):return sorted(json.dumps(x,sort_keys=True) for x in v)
    unsupported={'IMAGE_NOT_HASHED','JOINT_NAMES_AMBIGUOUS','BIND_DATA_UNSUPPORTED','CHANNEL_COMPARISON_UNSUPPORTED','ANIMATION_TIME_INVALID','ANIMATION_TIME_UNSUPPORTED','EXTERNAL_RESOURCES','REQUIRED_EXTENSIONS_REVIEW','MARKER_MISSING_OR_AMBIGUOUS','MULTIPLE_PARENTS','SPARSE_ACCESSOR_REVIEW','NONFINITE_FLOAT_ACCESSOR'}
    flags={i['code'] for r in (a,b) for i in r['issues']}
    return {'inventory_delta':{k:b['summary'][k]-v for k,v in a['summary'].items()},'images_exact':canonical(a['images'])==canonical(b['images']),'skins_exact':canonical(a['skins'])==canonical(b['skins']),'clips_exact':canonical(a['clips'])==canonical(b['clips']),'marker_local_lineage_exact':a['markers']==b['markers'] if a['requested_markers'] or b['requested_markers'] else None,'comparison_inconclusive':bool(flags&unsupported) or a['requested_markers']!=b['requested_markers'] or any(r['khronos']['status'] not in ('not_run','completed') or r['khronos'].get('errors',0)>0 or r['khronos'].get('truncated',False) for r in (a,b)),'scope':'No compara geometría, skin weights, pose evaluada, materiales, render ni unidades.'}

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Auditor parcial GLB 2.0, sin Blender')
    parser.add_argument('file');parser.add_argument('--baseline');parser.add_argument('--validator');parser.add_argument('--marker',action='append',default=[])
    args=parser.parse_args()
    try:
        result=inspect(args.file,args.validator,args.marker)
        if args.baseline:
            ref=inspect(args.baseline,args.validator,args.marker);result['baseline_comparison']=compare(ref,result);result['baseline_sha256']=ref['sha256']
        print(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))
    except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError) as e:parser.exit(2,str(e)+'\n')
