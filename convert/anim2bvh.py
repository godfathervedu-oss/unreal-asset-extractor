#!/usr/bin/env python3
"""UE4 uncooked Skeleton + AnimSequence .uasset -> BVH. Usage: anim2bvh.py <Content dir or project.zip> <out dir>"""
import sys, os, re, struct, math, json, zipfile, pathlib
I = lambda b, o: struct.unpack_from('<i', b, o)[0]

def names(b):
    o = 8
    if I(b, 4) != -4: o += 4
    ver = I(b, o); o += 8
    if I(b, 4) <= -8: o += 4                  # UE5 version
    legacy = I(b, 4)
    if legacy <= -9: o += 24                  # saved hash, header size
    c = I(b, o); o += 4
    for _ in range(c):
        if legacy <= -6: o += 20
        elif legacy == -2: o += 8
        else: o += 24 + max(I(b, o + 20), 0)
    o += 4 if legacy > -9 else 0              # header size
    o += 4 + I(b, o) + 4                     # folder name, package flags
    count, off = I(b, o), I(b, o + 4); out = []; o = off
    for _ in range(count):
        n = I(b, o); o += 4
        size = -n * 2 if n < 0 else n
        out.append(b[o:o + size].decode('utf-16-le' if n < 0 else 'latin1').rstrip('\0')); o += size + (4 if ver == 0 or ver >= 504 else 0)
    return out

def fname(b, o, nm):
    i, num = I(b, o), I(b, o + 4)
    if not (0 <= i < len(nm) and 0 <= num < 1000): raise ValueError
    return nm[i] + (f'_{num-1}' if num else '')

def skeleton(b, nm):
    for s in range(0, len(b) - 60):
        n = I(b, s)
        if not 2 <= n <= 1000: continue
        try:
            o, bones = s + 4, []
            for i in range(n):
                name, par, l = fname(b, o, nm), I(b, o + 8), I(b, o + 12)
                if not (-1 <= par < i and (par < 0) == (i == 0) and 0 < l < 200): raise ValueError
                bones.append((name, par)); o += 16 + l
            if I(b, o) != n: continue
            for fmt, size in (('<10d', 80), ('<10f', 40)):
                if o + 4 + size * n > len(b): continue
                pose = [struct.unpack_from(fmt, b, o + 4 + size * i) for i in range(n)]
                if all(abs(sum(v * v for v in p[:4]) - 1) <= .01 for p in pose): return bones, pose
        except (ValueError, struct.error): pass

def tracks(b, nm):
    for s in range(0, len(b) - 40):
        n = I(b, s)
        if not (1 <= n <= 1000 and I(b, s + 4) == 12): continue
        try:
            o, out = s + 4, []
            for _ in range(n):
                t = []
                for size, w in ((12, 3), (16, 4), (12, 3)):
                    c = I(b, o + 4)
                    if I(b, o) != size or not 0 <= c < 100000: raise ValueError
                    t.append([struct.unpack_from(f'<{w}f', b, o + 8 + size * k) for k in range(c)]); o += 8 + size * c
                out.append(t)
            return out
        except (ValueError, struct.error): pass

def track_names(b, nm, n, bones):
    for s in range(0, len(b) - 4 - 8 * n):
        if I(b, s) != n: continue
        try:
            got = [fname(b, s + 4 + 8 * i, nm) for i in range(n)]
        except ValueError: continue
        if len(set(got)) == n and set(got) <= bones: return got

# quaternions (x,y,z,w); UE is left handed, so mirror Y
def mul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return (aw*bx+ax*bw+ay*bz-az*by, aw*by-ax*bz+ay*bw+az*bx, aw*bz+ax*by-ay*bx+az*bw, aw*bw-ax*bx-ay*by-az*bz)
inv = lambda q: (-q[0], -q[1], -q[2], q[3])
rot = lambda q, v: mul(mul(q, (*v, 0)), inv(q))[:3]
def euler(q):  # R = Rz*Rx*Ry
    x, y, z, w = q
    r01, r11, r21 = 2*(x*y-z*w), 1-2*(x*x+z*z), 2*(y*z+x*w)
    r20, r22 = 2*(x*z-y*w), 1-2*(x*x+y*y)
    return [math.degrees(v) for v in (math.atan2(-r01, r11), math.asin(max(-1, min(1, r21))), math.atan2(-r20, r22))]

def world(bones, local):
    P, Q = [], []
    for i, (_, p) in enumerate(bones):
        q, t = local[i]
        q = (-q[0], q[1], -q[2], q[3]); t = (t[0], -t[1], t[2])
        if p < 0: P.append(t); Q.append(q)
        else: P.append([a+c for a, c in zip(P[p], rot(Q[p], t))]); Q.append(mul(Q[p], q))
    return P, Q

def bvh(bones, pose, names_, data, fps=30):
    ref = [(p[:4], p[4:7]) for p in pose]
    RP, RQ = world(bones, ref)
    kids = [[j for j, (_, p) in enumerate(bones) if p == i] for i in range(len(bones))]
    order, L = [], ['HIERARCHY']
    def node(i, d):
        order.append(i); p = bones[i][1]; pad = '  ' * d
        off = RP[i] if p < 0 else [a-c for a, c in zip(RP[i], RP[p])]
        L.extend([f'{pad}{"ROOT" if p < 0 else "JOINT"} {bones[i][0].replace(" ", "_")}', pad + '{',
                  '%s  OFFSET %.5f %.5f %.5f' % (pad, *off),
                  pad + '  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation'])
        for k in kids[i]: node(k, d + 1)
        if not kids[i]: L.extend([pad + '  End Site', pad + '  {', pad + '    OFFSET 0 0 1', pad + '  }'])
        L.append(pad + '}')
    node(0, 0)
    frames = max(max(len(k) for k in t) for t in data)
    L += ['MOTION', f'Frames: {frames}', f'Frame Time: {1/fps:.6f}']
    idx = {b[0]: i for i, b in enumerate(bones)}
    for f in range(frames):
        local = list(ref)
        for name, (pos, rots, _) in zip(names_, data):
            i = idx[name]
            local[i] = (rots[min(f, len(rots)-1)] if rots else local[i][0], pos[min(f, len(pos)-1)] if pos else local[i][1])
        P, Q = world(bones, local)
        D = [mul(q, inv(r)) for q, r in zip(Q, RQ)]
        row = []
        for i in order:
            p = bones[i][1]
            t = P[i] if p < 0 else rot(inv(D[p]), [a-c for a, c in zip(P[i], P[p])])
            row += list(t) + euler(D[i] if p < 0 else mul(inv(D[p]), D[i]))
        L.append(' '.join('%.5f' % v for v in row))
    return '\n'.join(L) + '\n'

def main(src, out):
    if src.endswith('.zip'):
        z = zipfile.ZipFile(src); files = ((n, z.read(n)) for n in z.namelist() if n.endswith('.uasset'))
    else: files = ((str(p), p.read_bytes()) for p in pathlib.Path(src).rglob('*.uasset'))
    skels, anims, failed = [], [], []
    for path, b in files:
        if b[:4] != b'\xc1\x83\x2a\x9e': continue
        try: nm = names(b)
        except Exception: failed.append(path); continue
        t = tracks(b, nm) if 'AnimSequence' in nm else None
        if t: anims.append((path, b, nm, t))
        elif 'Skeleton' in nm or 'SkeletalMesh' in nm:
            s = skeleton(b, nm)
            if s: skels.append(s)
    os.makedirs(out, exist_ok=True); done = []
    for path, b, nm, t in anims:
        for bones, pose in skels:
            tn = track_names(b, nm, len(t), {x[0] for x in bones})
            if tn:
                name = pathlib.Path(path).stem
                open(os.path.join(out, name + '.bvh'), 'w').write(bvh(bones, pose, tn, t)); done.append(name); break
        else: failed.append(path)
    print(json.dumps({'skeletons': len(skels), 'animations_with_tracks': len(anims), 'converted': done, 'failed': failed, 'fps_assumed': 30}))

if __name__ == '__main__': main(*sys.argv[1:3])
