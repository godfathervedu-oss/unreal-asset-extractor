"""UE5 AnimSequence (Control Rig channels) -> {bone: (seconds, translations, quats)} in UE space."""
import math, struct
import numpy as np
from anim2bvh import I

def quat(roll, pitch, yaw):
    r, p, y = (math.radians(v)/2 for v in (roll, pitch, yaw))
    sr, cr, sp, cp, sy, cy = math.sin(r), math.cos(r), math.sin(p), math.cos(p), math.sin(y), math.cos(y)
    return (cr*sp*sy-sr*cp*cy, -cr*sp*cy-sr*cp*sy, cr*cp*sy-sr*sp*cy, cr*cp*cy+sr*sp*sy)

def channels(b):
    s, out = 0, []
    while 0 <= (s := b.find(b'\x04\0\0\0', s)) < len(b)-20:
        if True:
            n = I(b, s+4)
            if 0 <= n < 100000 and s+20+32*n <= len(b) and I(b, s+8+4*n) == 28 and I(b, s+12+4*n) == n:
                t = struct.unpack_from(f'<{n}i', b, s+8)
                if all(x < y for x, y in zip(t, t[1:])):
                    d = s+16+4*n
                    v = [struct.unpack_from('<f', b, d+28*i)[0] for i in range(n)]
                    end = d+28*n
                    out.append((s, end, t, v or [struct.unpack_from('<f', b, end)[0]])); s = end; continue
        s += 1
    return out

def parse(b, nm):
    ch = channels(b); out = {}
    for k in range(8, len(ch)):
        a = ch[k][1]; z = ch[k+1][0] if k+1 < len(ch) else min(len(b), a+600)
        name = next((nm[I(b, o)] for o in range(a, z-7) if 0 < I(b, o) < len(nm) and nm[I(b, o)].endswith('_CONTROL') and I(b, o+4) == 0), None)
        if not name: continue
        g = ch[k-8:k+1]
        ticks = sorted({x for c in g for x in c[2]}) or [0]
        sample = lambda c: np.interp(ticks, c[2], c[3]) if c[2] else np.full(len(ticks), c[3][0])
        v = [sample(c) for c in g]
        sec = np.array(ticks, 'f4')/24000.0          # UE default tick resolution
        out[name[:-8]] = (sec-sec[0], np.stack(v[:3], 1), np.array([quat(*r) for r in zip(*v[3:6])]))
    return out
