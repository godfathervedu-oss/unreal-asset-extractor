"""MeshDescription -> glTF binary (.glb) with skin + animations, and tagged-property dumps."""
import json, struct, re
import numpy as np
from anim2bvh import I, fname

def fstr(s): return struct.pack('<i', len(s)+1)+s.encode()+b'\0'
def find(p, name, start):
    i = p.find(fstr(name), start)
    if i < 0: raise ValueError('no '+name)
    return i+len(fstr(name))
def array(p, name, start, size, dtype):
    o = find(p, name, start); ext, num = I(p, o+4), I(p, o+8); count = num*max(ext, 1)
    d = p.index(struct.pack('<ii', size, count), o+12, o+96)+8
    return np.frombuffer(p, dtype, count*size//np.dtype(dtype).itemsize, d)

def mesh(p):
    v = find(p, 'Vertices', 0); vi = find(p, 'VertexInstances', v); tr = find(p, 'Triangles', vi)
    pos = array(p, 'Position ', v, 12, '<f4').reshape(-1, 3)
    vert = array(p, 'VertexIndex', vi, 4, '<i4')
    uv = array(p, 'TextureCoordinate', vi, 8, '<f4').reshape(-1, 2)
    nor = array(p, 'Normal', vi, 12, '<f4').reshape(-1, 3)
    tri = array(p, 'VertexInstanceIndex', tr, 4, '<i4').reshape(-1, 3)
    grp = array(p, 'PolygonGroupIndex', tr, 4, '<i4')
    ok = ((tri >= 0) & (tri < len(vert))).all(1); tri, grp = tri[ok], grp[ok]
    used = np.unique(tri); 
    if ((vert[used] < 0) | (vert[used] >= len(pos))).any(): raise ValueError('bad indices')
    m = dict(pos=pos, vert=vert, uv=uv, nor=nor, tri=tri, grp=grp, weights=None, bones=None)
    try:
        o = find(p, 'SkinWeights', v); num, chunks = I(p, o+8), I(p, o+16); o += 20; W = []
        for _ in range(chunks):
            d = I(p, o); data = np.frombuffer(p, '<u4', d, o+4); o += 4+4*d
            n = I(p, o); starts = np.frombuffer(p, '<i4', n, o+4); counts = np.frombuffer(p, '<i4', n, o+4+4*n); o += 4+12*n
            W += [sorted(((int(x) >> 16, int(x) & 65535) for x in data[s:s+c]), key=lambda t: -t[1])[:4] for s, c in zip(starts, counts)]
        b = find(p, 'BonesElementName', 0); o = find(p, 'Name', b); n = I(p, o+8); o += 24; names = []
        for _ in range(n):
            l = I(p, o); names.append(p[o+4:o+3+l].decode('latin1')); o += 4+l
        parent = array(p, 'ParentIndex', b, 4, '<i4')
        pose = np.frombuffer(p, '<f8', n*10, find(p, 'Pose', b)+24).reshape(n, 10)
        m['weights'] = W; m['bones'] = [(names[i], int(parent[i])) for i in range(n)]; m['pose'] = pose
    except (ValueError, struct.error): pass
    return m

S = [0, 2, 1]                                   # UE (Z up, left handed, cm) -> glTF (Y up, metres)
def cq(q): return np.stack([-q[..., 0], -q[..., 2], -q[..., 1], q[..., 3]], -1)
def mat(q, t):
    x, y, z, w = q/np.linalg.norm(q)
    M = np.eye(4); M[:3, :3] = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]; M[:3, 3] = t
    return M

def glb(path, m=None, bones=None, pose=None, anims=()):
    blob = bytearray(); g = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': []}], 'nodes': [], 'accessors': [], 'bufferViews': []}
    def acc(a, kind, ct, minmax=False, target=None):
        while len(blob) % 4: blob.append(0)
        view = {'buffer': 0, 'byteOffset': len(blob), 'byteLength': a.nbytes}
        if target: view['target'] = target
        g['bufferViews'].append(view); blob.extend(a.tobytes())
        d = {'bufferView': len(g['bufferViews'])-1, 'componentType': ct, 'count': len(a), 'type': kind}
        if minmax: d['min'] = np.atleast_1d(a.min(0)).tolist(); d['max'] = np.atleast_1d(a.max(0)).tolist()
        g['accessors'].append(d); return len(g['accessors'])-1
    index = {}
    if bones:
        world = []
        for i, (name, par) in enumerate(bones):
            q, t, s = cq(pose[i, :4]), pose[i, 4:7][S]*.01, pose[i, 7:10][S]
            g['nodes'].append({'name': name, 'rotation': q.tolist(), 'translation': t.tolist(), 'scale': s.tolist()}); index[name] = i
            L = mat(q, t) @ np.diag([*s, 1]); world.append(L if par < 0 else world[par] @ L)
            if par < 0: g['scenes'][0]['nodes'].append(i)
            else: g['nodes'][par].setdefault('children', []).append(i)
    if m is not None:
        vi = np.unique(m['tri']); remap = np.zeros(vi.max()+1, 'u4'); remap[vi] = np.arange(len(vi))
        v = m['vert'][vi]; P = (m['pos'][v][:, S]*.01).astype('<f4'); N = m['nor'][vi][:, S].astype('<f4')
        N = N/np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-8); N[np.linalg.norm(N, axis=1) < .5] = (0, 1, 0)
        T = remap[m['tri']]
        face = np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]])
        if (face*N[T].sum(1)).sum() < 0: T = T[:, ::-1]
        attr = {'POSITION': acc(P, 'VEC3', 5126, True, 34962), 'NORMAL': acc(N.astype('<f4'), 'VEC3', 5126, target=34962),
                'TEXCOORD_0': acc(m['uv'][vi].astype('<f4'), 'VEC2', 5126, target=34962)}
        if bones and m['weights']:
            J = np.zeros((len(vi), 4), '<u2'); W = np.zeros((len(vi), 4), '<f4')
            for k, x in enumerate(v):
                for j, (bone, w) in enumerate(m['weights'][x]): J[k, j], W[k, j] = bone, w
                W[k] = W[k]/W[k].sum() if W[k].sum() else (1, 0, 0, 0)
            J[W == 0] = 0
            attr['JOINTS_0'] = acc(J, 'VEC4', 5123, target=34962); attr['WEIGHTS_0'] = acc(W, 'VEC4', 5126, target=34962)
        groups = np.unique(m['grp'])
        g['materials'] = [{'name': f'slot_{k}', 'doubleSided': True} for k in groups]
        g['meshes'] = [{'primitives': [{'attributes': attr, 'material': i, 'indices': acc(np.ascontiguousarray(T[m['grp'] == k].ravel()).astype('<u4'), 'SCALAR', 5125, target=34963)} for i, k in enumerate(groups)]}]
        node = {'name': 'mesh', 'mesh': 0}
        if 'JOINTS_0' in attr:
            ibm = np.stack([np.linalg.inv(w).T for w in world]).astype('<f4')
            g['skins'] = [{'joints': list(range(len(bones))), 'inverseBindMatrices': acc(ibm.reshape(-1, 16), 'MAT4', 5126)}]; node['skin'] = 0
        g['nodes'].append(node); g['scenes'][0]['nodes'].append(len(g['nodes'])-1)
    for name, tracks in anims:
        a = {'name': name, 'samplers': [], 'channels': []}
        for bone, (sec, tr, q) in tracks.items():
            if bone not in index or not len(sec): continue
            times = {}
            for kind, val, typ in (('translation', tr[:, S]*.01 if len(tr) else tr, 'VEC3'), ('rotation', cq(q) if len(q) else q, 'VEC4')):
                if not len(val): continue
                n = len(val); key = n
                if key not in times: times[key] = acc((sec if len(sec) == n else np.arange(n)/30).astype('<f4'), 'SCALAR', 5126, True)
                a['samplers'].append({'input': times[key], 'output': acc(val.astype('<f4'), typ, 5126)})
                a['channels'].append({'sampler': len(a['samplers'])-1, 'target': {'node': index[bone], 'path': kind}})
        if a['channels']: g.setdefault('animations', []).append(a)
    while len(blob) % 4: blob.append(0)
    g['buffers'] = [{'byteLength': len(blob)}]
    j = json.dumps(g).encode(); j += b' '*(-len(j) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sIIII', b'glTF', 2, 28+len(j)+len(blob), len(j), 0x4E4F534A)+j+struct.pack('<II', len(blob), 0x004E4942)+blob)

def props(b, nm):
    """UE 5.4+ tagged properties, found by scanning. For ragdolls, montages, materials etc."""
    def typename(o):
        name = fname(b, o, nm); n = I(b, o+8); o += 12; inner = []
        if not 0 <= n <= 4: raise ValueError
        for _ in range(n): t, o = typename(o); inner.append(t)
        return (name, inner), o
    def block(o, depth=0):
        out = []
        while depth < 8:
            name = fname(b, o, nm)
            if name == 'None': return out, o+8
            (typ, inner), o = typename(o+8)
            if not typ.endswith('Property'): raise ValueError
            size, flags = I(b, o), b[o+4]; o += 5
            if flags & 1: o += 4
            if flags & 2: o += 16
            if not 0 <= size <= len(b)-o: raise ValueError
            out.append([name, value(o, size, typ, inner, flags, depth)]); o += size
        raise ValueError
    def value(o, size, typ, inner, flags, depth):
        try:
            if typ == 'BoolProperty': return bool(flags & 16)
            if typ == 'FloatProperty': return struct.unpack_from('<f', b, o)[0]
            if typ == 'IntProperty': return I(b, o)
            if typ in ('NameProperty', 'EnumProperty') and size == 8: return fname(b, o, nm)
            if typ == 'StructProperty':
                if flags & 8: return list(struct.unpack_from(f'<{size//8}d', b, o)) if size in (24, 32) else b[o:o+min(size, 64)].hex()
                return dict(block(o, depth+1)[0])
            if typ == 'ArrayProperty' and inner and inner[0][0] == 'StructProperty':
                p, items = o+4, []
                for _ in range(min(I(b, o), 500)): d, p = block(p, depth+1); items.append(dict(d))
                return items
        except (ValueError, struct.error, IndexError): pass
        return f'<{typ} {size} bytes>'
    found, o = [], 0
    while o < len(b)-24 and len(found) < 2000:
        if 0 <= I(b, o) < len(nm) and I(b, o+4) < 1000:
            try:
                d, end = block(o)
                if d: found.append(dict(d)); o = end; continue
            except (ValueError, struct.error, IndexError): pass
        o += 1
    return found

def boxman(bones, pose):
    """Simple box figure skinned to a skeleton, so clips open with a visible, real armature."""
    W = []
    for i, (_, par) in enumerate(bones):
        L = mat(pose[i, :4], pose[i, 4:7]); W.append(L if par < 0 else W[par] @ L)
    P, weights, tri = [], [], []
    for i, (_, par) in enumerate(bones):
        if par < 0: continue
        a, b = W[par][:3, 3], W[i][:3, 3]; d = b-a; length = np.linalg.norm(d)
        if length < .5: continue
        u = np.cross(d/length, [0, 0, 1] if abs(d[2]/length) < .9 else [1, 0, 0]); u /= np.linalg.norm(u); v = np.cross(d/length, u)
        r = min(5, length*.18); n = len(P)
        P += [p+r*q for p in (a, b) for q in (u, v, -u, -v)]; weights += [[(par, 1)]]*8
        for k in range(4):
            j = (k+1) % 4; tri += [(n+k, n+j, n+4+j), (n+k, n+4+j, n+4+k)]
        tri += [(n, n+3, n+2), (n, n+2, n+1), (n+4, n+5, n+6), (n+4, n+6, n+7)]
    if not tri: return
    P = np.array(P); c = np.repeat(P.reshape(-1, 8, 3).mean(1), 8, 0); N = P-c; N /= np.linalg.norm(N, axis=1, keepdims=True)
    return dict(pos=P, vert=np.arange(len(P)), uv=np.zeros((len(P), 2)), nor=N, tri=np.array(tri), grp=np.zeros(len(tri), int), weights=weights)
