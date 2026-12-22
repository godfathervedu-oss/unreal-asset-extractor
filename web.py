"""Browser driver (Pyodide): converts one asset at a time and saves in parts."""
import io, sys, json, zipfile, types, pathlib, collections, runpy
try:
    import js; from pyodide.ffi import to_js
    ooz = types.ModuleType('ooz'); ooz.decompress = lambda d, n: js.oozDecompress(to_js(d), n).to_bytes(); sys.modules['ooz'] = ooz
except ImportError: pass
import extract as X, scene

def run(src, send, log, limit=60 << 20):
    z = zipfile.ZipFile(src); bad = []; cover = collections.defaultdict(collections.Counter)
    buf = z_out = None; part = size = 0
    def flush():
        nonlocal z_out, size
        if z_out: z_out.close(); send(f'converted_part{part}.zip', buf.getvalue()); z_out = None; size = 0
    def put(path, data):
        nonlocal buf, z_out, part, size
        if not z_out: part += 1; buf = io.BytesIO(); z_out = zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED, compresslevel=1)
        z_out.writestr(path, data); size += len(data)
        if size > limit: flush()
    def glb(path, **kw):
        scene.glb('a.glb', **kw); put(path, pathlib.Path('a.glb').read_bytes())
    rigs, later = [], []
    names = [n for n in z.namelist() if not n.endswith('/') and not X.SKIP.search(n) and '..' not in n.split('/')]
    def handle(n, i, total, second=False):
        log(f'{i+1}/{total} {n.rsplit("/", 1)[-1]}')
        b = z.read(n); ext = n.rsplit('.', 1)[-1].lower(); rel = n.split('Content/', 1)[-1].lstrip('/'); stem = rel.rsplit('.', 1)[0]
        if ext not in ('uasset', 'umap'):
            if ext not in ('ubulk', 'uptnl', 'uexp'):
                put(f"Already_Portable/{next((k for k, v in X.PORTABLE.items() if ext in v.split()), 'Other')}/{rel}", b)
            return
        cls = X.classify(n, b)
        if cls == 'AnimSequence' and not second: later.append(n); return
        cover[cls]['found'] += 1
        row = {'errors': []}; meshes, anims = [], []; done = 0
        try:
            if cls != 'AnimSequence':
                found = list(X.embedded(b))
                for p in X.payloads(b, row['errors']):
                    hits = list(X.embedded(p))
                    if not hits and cls == 'Texture2D':
                        png = X.raw_texture(p, b); hits = [('png', png)] if png else []
                    found += hits
                for k, (e, data) in enumerate(found): put(f'Converted/Media/{stem}_{k}.{e}', data); done = 1
            if cls in ('StaticMesh', 'SkeletalMesh', 'AnimSequence'): done = 0
            X.convert_asset(cls, stem, b, meshes, anims, put, row)
            for _, name, m in meshes:
                if m['bones']:
                    glb(f'Converted/Characters/{stem}.glb', m=m, bones=m['bones'], pose=m['pose']); rigs.append((m['bones'], m['pose']))
                else: glb(f'Converted/Models/{stem}.glb', m=m)
                done = 1
            for name, t in anims:
                have = lambda r: len({x for x, _ in r[0]} & set(t)) / len(r[0])
                rig = max(rigs, key=have, default=None)
                if rig and have(rig) > .8:
                    glb(f'Converted/Animations/{stem}.glb', m=scene.boxman(*rig), bones=rig[0], pose=rig[1], anims=[(stem.rsplit('/', 1)[-1], t)]); done = 1
                else: row['errors'].append('no matching skeletal mesh')
        except Exception as e: row['errors'].append(f'{type(e).__name__}: {e}')
        cover[cls]['converted'] += done
        if row['errors']: bad.append({'file': n, 'errors': row['errors'][:3]})
    for i, n in enumerate(names): handle(n, i, len(names))
    for i, n in enumerate(later): handle(n, i, len(later), True)
    anim = cover['AnimSequence']
    if anim['found'] and not anim['converted']:   # UE4 projects
        try:
            sys.argv = ['anim2bvh', src, 'bvh']; runpy.run_path(X.A.__file__, run_name='__main__')
        except (Exception, SystemExit) as e: log(f'BVH: {e}')
        for f in pathlib.Path('bvh').glob('*.bvh'): put(f'Converted/Animations/{f.name}', f.read_bytes()); anim['converted'] += 1
    put('Reports/coverage.json', json.dumps(cover, indent=1)); put('Reports/failures.json', json.dumps(bad, indent=1)); flush()
    return dict(cover)
