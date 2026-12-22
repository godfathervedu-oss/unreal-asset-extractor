#!/usr/bin/env python3
"""python extract.py project.zip [out.zip] [--json]  |  python extract.py --ui
UE4/UE5 project zip -> organised zip of usable files. Needs: pip install pyooz numpy pillow (bpy==4.2.0 for FBX)."""
import sys, os, re, io, json, zlib, struct, zipfile, tempfile, subprocess, collections, pathlib
HERE = pathlib.Path(__file__).parent; sys.path.insert(0, str(HERE / 'convert'))
import anim2bvh as A
import anim5, scene
import numpy as np
SKIP = re.compile(r'(^|/)(Intermediate|DerivedDataCache|Binaries|Saved|\.git|\.vs)/', re.I)
PORTABLE = {'Models': 'fbx obj gltf glb usd usda usdz abc blend', 'Textures': 'png jpg jpeg tga bmp exr hdr psd dds svg tif',
            'Audio': 'wav mp3 ogg flac', 'Video': 'mp4 mov webm', 'Fonts': 'ttf otf', 'Data': 'csv json xml txt md',
            'Code': 'cpp h hpp c cs py usf ush', 'Config': 'ini uproject uplugin'}
CLASSES = ('AnimBlueprint AnimMontage AnimSequence BlendSpace1D BlendSpace PoseSearchDatabase PoseSearchSchema ChooserTable PoseAsset '
  'PhysicsAsset PhysicsControlAsset IKRigDefinition IKRetargeter ControlRigBlueprint SkeletalMesh Skeleton StaticMesh NiagaraSystem '
  'ParticleSystem MaterialInstanceConstant MaterialFunction WidgetBlueprint LevelSequence SoundCue MetaSoundSource SoundWave BehaviorTree '
  'DataTable CurveTable CurveFloat InputAction InputMappingContext TextureCube Texture2D Material World Blueprint').split()

def classify(name, b):
    if name.endswith('.umap'): return 'World'
    if '__ExternalActors__' in name or '__ExternalObjects__' in name: return 'LevelActor'
    stem = re.escape(pathlib.PurePosixPath(name).stem.encode('latin1', 'ignore'))
    m = re.search(stem + rb'\x00[\s\S]{4}(?:/Script/\w+\.)?(' + '|'.join(CLASSES).encode() + rb')\x00', b)
    if m: return m[1].decode()
    return next((c for c in CLASSES if re.search(rb'(?<![A-Za-z])' + c.encode() + rb'(?![A-Za-z])', b[:200000])), 'Other')

def payloads(b, errors):
    """Decompressed bulk data: UE5 FCompressedBuffer (none/Oodle) and UE4 zlib chunks."""
    for m in re.finditer(rb'\xb7\x75\x63\x62', b):
        o = m.start()
        try:
            method, exp = b[o+8], b[o+11]; n, raw, total = struct.unpack_from('>IQQ', b, o+12)
            if not 0 < raw < 1 << 30: continue
            if method == 0: yield b[o+64:o+64+raw]; continue
            if method != 3: errors.append(f'compression method {method}'); continue
            import ooz
            sizes = struct.unpack_from(f'>{n}I', b, o+64); p = o+64+4*n; out = bytearray()
            for s in sizes:
                want = min(1 << exp, raw - len(out)); chunk = b[p:p+s]; p += s
                out += chunk if s == want else ooz.decompress(chunk, want)
            yield bytes(out)
        except Exception as e: errors.append(f'UE5 buffer: {e}')
    for m in re.finditer(rb'\xc1\x83\x2a\x9e\x00\x00\x00\x00', b):
        o = m.start()
        try:
            size, _, raw = struct.unpack_from('<qqq', b, o+8)
            if not (0 < size and 0 < raw < 1 << 30): continue
            n = -(-raw // size); p = o+32+16*n; out = b''
            for k in range(n):
                s = struct.unpack_from('<q', b, o+32+16*k)[0]; out += zlib.decompress(b[p:p+s]); p += s
            yield out
        except Exception: pass

def embedded(b):
    for m in re.finditer(rb'\x89PNG\r\n\x1a\n', b):
        e = b.find(b'IEND', m.start())
        if e > 0: yield 'png', b[m.start():e+8]
    for m in re.finditer(rb'RIFF....WAVE', b, re.S):
        n = struct.unpack_from('<I', b, m.start()+4)[0] + 8
        if m.start()+n <= len(b): yield 'wav', b[m.start():m.start()+n]
    for sig, ext in ((b'\xff\xd8\xff', 'jpg'), (b'OggS', 'ogg'), (b'v/1\x01', 'exr'), (b'Kaydara FBX', 'fbx')):
        if b.startswith(sig): yield ext, b

def raw_texture(b, header):
    """Uncompressed source pixels, sized from the asset registry 'Dimensions' tag."""
    m = re.search(rb'Dimensions\x00[\s\S]{4}(\d+)x(\d+)', header)
    if not m: return
    w, h = int(m[1]), int(m[2])
    from PIL import Image
    mode = {4: ('RGBA', 'BGRA'), 1: ('L', 'L')}.get(len(b) // (w*h) if w*h and len(b) % (w*h) == 0 else 0)
    if mode:
        f = io.BytesIO(); Image.frombytes(mode[0], (w, h), b, 'raw', mode[1]).save(f, 'PNG'); return f.getvalue()

def convert_asset(cls, stem, b, meshes, anims, put, row):
    try:
        if cls in ('StaticMesh', 'SkeletalMesh'):
            for p in payloads(b, []):
                if scene.fstr('Vertices') in p[:64]:
                    meshes.append((cls, stem, scene.mesh(p))); break
        elif cls == 'AnimSequence':
            nm = A.names(b); t = anim5.parse(b, nm)
            if not t:
                raw = A.tracks(b, nm)
                tn = raw and A.track_names(b, nm, len(raw), set(nm))
                if tn: t = {n: (np.arange(max(len(k) for k in tr))/30, np.array(tr[0]), np.array(tr[1])) for n, tr in zip(tn, raw)}
            if t: anims.append((stem, t))
            else: row['errors'].append('animation data not decoded')
        if cls in ('PhysicsAsset', 'AnimMontage', 'BlendSpace', 'MaterialInstanceConstant', 'NiagaraSystem', 'PoseSearchDatabase', 'DataTable', 'Blueprint', 'LevelActor'):
            d = scene.props(b, A.names(b))
            if d:
                kind = 'Ragdoll' if cls == 'PhysicsAsset' else cls
                put(f'Analysis/{kind}/{stem}.json', json.dumps(d, indent=1, default=str))
    except Exception as e: row['errors'].append(f'{type(e).__name__}: {e}')

def fbx(t, man, size=25):
    """GLB -> FBX in small batches, so one hang or crash cannot silently lose the rest."""
    files = sorted(pathlib.Path(t).rglob('*.glb'))
    if not files: return
    if subprocess.run([sys.executable, '-c', 'import bpy'], capture_output=True).returncode:
        man.append({'file': '(all models)', 'outputs': [], 'errors': ['FBX skipped: bpy is not installed (needs Python 3.11); GLB only']}); return
    for i in range(0, len(files), size):
        batch = files[i:i+size]
        print(f'FBX {i+1}-{i+len(batch)} of {len(files)}', file=sys.stderr, flush=True)
        try: subprocess.run([sys.executable, str(HERE/'convert/glb2fbx.py'), *map(str, batch)], capture_output=True, timeout=1800)
        except subprocess.TimeoutExpired: pass
        for f in batch:
            if not f.with_suffix('.fbx').exists(): man.append({'file': f.name, 'outputs': [], 'errors': ['FBX export failed; use the GLB']})

def build(meshes, anims, put, man):
    unmatched = []
    with tempfile.TemporaryDirectory() as t:
        used = set()
        def emit(path, stem, **kw):
            f = os.path.join(t, 'a.glb')
            try:
                scene.glb(f, **kw); put(f'{path}/{stem}.glb', pathlib.Path(f).read_bytes())
                d = pathlib.Path(t, path, stem + '.glb'); d.parent.mkdir(parents=True, exist_ok=True); d.write_bytes(pathlib.Path(f).read_bytes())
            except Exception as e: man.append({'file': stem, 'outputs': [], 'errors': [f'export: {e}']})
        rigs = []
        for cls, stem, m in meshes:
            if m['bones']:
                have = {n for n, _ in m['bones']}
                mine = [(n, tr) for n, tr in anims if len(set(tr) & have) > .8*len(have)]
                used.update(n for n, _ in mine); rigs.append(m)
                emit('Converted/Characters', stem, m=m, bones=m['bones'], pose=m['pose'], anims=mine)
            else: emit('Converted/Models', stem, m=m)
        for stem, tr in anims:
            rig = next((r for r in rigs if len(set(tr) & {n for n, _ in r['bones']}) > .8*len(r['bones'])), None)
            if rig: emit('Converted/Animations', stem, m=scene.boxman(rig['bones'], rig['pose']), bones=rig['bones'], pose=rig['pose'], anims=[(pathlib.PurePosixPath(stem).name, tr)])
            else: unmatched.append(stem)
        pathlib.Path(t, 'a.glb').unlink(missing_ok=True)   # scratch file, not an output
        fbx(t, man)
        for x in pathlib.Path(t).rglob('*.fbx'): put(x.relative_to(t).as_posix(), x.read_bytes())
    return unmatched

def run(src, dst, log=lambda s: None):
    z = zipfile.ZipFile(src); out = zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED); man = []; count = collections.Counter(); seen = set()
    def put(path, data):
        if path not in seen: seen.add(path); out.writestr(path, data); count[path.split('/')[0] + '/' + path.split('/')[1]] += 1
    names = [n for n in z.namelist() if not n.endswith('/') and not SKIP.search(n) and '..' not in n.split('/')]
    meshes, anims = [], []
    for i, n in enumerate(names):
        log(f'{i+1}/{len(names)} {n}')
        b = z.read(n); ext = n.rsplit('.', 1)[-1].lower(); rel = n.split('Content/', 1)[-1].lstrip('/'); stem = rel.rsplit('.', 1)[0]
        row = {'file': n, 'outputs': [], 'errors': []}; man.append(row)
        if ext not in ('uasset', 'umap', 'ubulk', 'uptnl', 'uexp'):
            cat = next((k for k, v in PORTABLE.items() if ext in v.split()), 'Other')
            put(f'Already_Portable/{cat}/{rel}', b); continue
        cls = row['class'] = classify(n, b); found = []
        for e in embedded(b): found.append(e)
        for k, p in enumerate(payloads(b, row['errors'])):
            hits = list(embedded(p))
            if not hits and cls == 'Texture2D':
                png = raw_texture(p, b); hits = [('png', png)] if png else []
            if hits: found += hits
            else: put(f'Raw_Data/{cls}/{stem}_{k}.bin', p); row['outputs'].append('raw')
        good = []
        for e, data in found:
            if e == 'png':
                from PIL import Image
                try: Image.open(io.BytesIO(data)).load()
                except Exception: row['errors'].append('skipped a damaged PNG'); continue
            good.append((e, data))
        found = good
        for k, (e, data) in enumerate(found):
            if e == 'png' and max(struct.unpack('>II', data[16:24])) <= 256: cat = 'Previews'
            else: cat = {'png': 'Textures', 'jpg': 'Textures', 'exr': 'Textures', 'wav': 'Audio', 'ogg': 'Audio', 'fbx': 'Models'}[e]
            path = f'Converted/{cat}/{stem}{"_%d" % k if k else ""}.{e}'; put(path, data); row['outputs'].append(path)
        convert_asset(cls, stem, b, meshes, anims, put, row)
        put(f'Needs_Unreal/{cls}/{rel}', b)
        src_files = re.findall(rb'[A-Za-z0-9_ .:/\\-]+\.(?:fbx|FBX|obj|wav|png|tga|psd)', b)
        if src_files: row['imported_from'] = sorted({s.decode('latin1') for s in src_files})
        row['uses'] = sorted({s.decode() for s in re.findall(rb'/Game/[A-Za-z0-9_/]+', b)})
    log('Building models and characters')
    unmatched = build(meshes, anims, put, man)
    log('Converting UE4 animations')
    with tempfile.TemporaryDirectory() as t:
        r = subprocess.run([sys.executable, str(HERE/'convert/anim2bvh.py'), str(src), t], capture_output=True, text=True)
        for f in pathlib.Path(t).glob('*.bvh'):
            put(f'Converted/Animations/{f.name}', f.read_bytes())
            x = f.with_suffix('.fbx')
            subprocess.run([sys.executable, str(HERE/'convert/bvh2fbx.py'), '--', str(f), str(x)], capture_output=True)
            if x.exists(): put(f'Converted/Animations/{x.name}', x.read_bytes())
    put('Tools/run_in_unreal/ue_export_all.py', (HERE/'ue_export_all.py').read_bytes())
    stems = lambda folder, ext: {p[len(folder):-len(ext)] for p in seen if p.startswith(folder) and p.endswith(ext)}
    cover = {}
    for r in man:
        if 'class' in r: cover.setdefault(r['class'], {'found': 0})['found'] += 1
    a_glb, a_fbx = stems('Converted/Animations/', '.glb') | stems('Converted/Animations/', '.bvh'), stems('Converted/Animations/', '.fbx')
    done = {p.rsplit('/', 1)[-1] for p in a_glb}
    for u in unmatched:
        if u.rsplit('/', 1)[-1] not in done: man.append({'file': u, 'outputs': [], 'errors': ['animation decoded but not exported: no matching skeletal mesh in the zip']})
    cover.setdefault('AnimSequence', {'found': 0}).update(converted=len(a_glb), fbx=len(a_fbx))
    put('Reports/all/coverage.json', json.dumps(cover, indent=1))
    summary = {'animations': cover['AnimSequence'], 'files': len(names), 'folders': dict(sorted(count.items())), 'errors': sum(len(r['errors']) for r in man)}
    put('Reports/all/manifest.json', json.dumps({'summary': summary, 'files': man}, indent=1)); out.close(); return summary

PAGE = b'''<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Unreal asset extractor</title>
<style>:root{color-scheme:light dark}body{font:16px system-ui;max-width:44rem;margin:auto;padding:1.5rem}label{display:block;border:2px dashed #2a9d9d;padding:3rem;text-align:center}
td{border-bottom:1px solid #8886;padding:.35rem 1rem .35rem 0}a{font-size:1.2rem}</style><h1>Unreal asset extractor</h1><label id=d>Drop a project .zip or choose one<br><input type=file id=f accept=.zip></label><p id=s></p><table id=t></table>
<script>async function go(x){s.textContent='Extracting. Large projects take a while.';t.innerHTML='';try{const r=await fetch('/run',{method:'POST',body:x}),j=await r.json();if(!r.ok)throw Error(j.error);
for(const[k,v]of Object.entries(j.folders)){const w=t.insertRow();w.insertCell().textContent=k;w.insertCell().textContent=v}s.innerHTML='<a href=/out.zip download=extracted.zip>Download extracted files</a>'}catch(e){s.textContent='Failed: '+e.message}}
f.onchange=()=>go(f.files[0]);d.ondragover=e=>e.preventDefault();d.ondrop=e=>{e.preventDefault();go(e.dataTransfer.files[0])}</script>'''

def ui():
    import http.server, shutil
    tmp = tempfile.mkdtemp()
    class H(http.server.BaseHTTPRequestHandler):
        def send(s, code, kind, body):
            s.send_response(code); s.send_header('Content-Type', kind); s.end_headers(); s.wfile.write(body)
        def local(s): return s.headers.get('Host', '').split(':')[0] in ('127.0.0.1', 'localhost')
        def do_GET(s):
            if not s.local(): return s.send(403, 'text/plain', b'')
            if s.path == '/out.zip' and os.path.exists(tmp+'/out.zip'):
                s.send_response(200); s.end_headers()
                with open(tmp+'/out.zip', 'rb') as f: shutil.copyfileobj(f, s.wfile)
            else: s.send(200, 'text/html', PAGE)
        def do_POST(s):
            origin = s.headers.get('Origin', '')
            if not s.local() or not re.match(r'http://(127\.0\.0\.1|localhost):', origin): return s.send(403, 'text/plain', b'')
            try:
                left = int(s.headers['Content-Length'])
                with open(tmp+'/in.zip', 'wb') as f:
                    while left:
                        c = s.rfile.read(min(left, 1 << 20))
                        if not c: break
                        f.write(c); left -= len(c)
                s.send(200, 'application/json', json.dumps(run(tmp+'/in.zip', tmp+'/out.zip', print)).encode())
            except Exception as e: s.send(500, 'application/json', json.dumps({'error': str(e)}).encode())
    print('Open http://127.0.0.1:8765'); http.server.HTTPServer(('127.0.0.1', 8765), H).serve_forever()

if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x != '--json']
    if a == ['--ui']: ui()
    elif not a: sys.exit(__doc__)
    else: print(json.dumps(run(a[0], a[1] if len(a) > 1 else 'extracted.zip', lambda s: print(s, file=sys.stderr)), indent=1))
