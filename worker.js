import { loadPyodide } from 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.mjs';
import { decompress } from 'https://cdn.jsdelivr.net/npm/ooz-wasm@2.0.0/index.js';
self.oozDecompress = decompress;
self.emit = (name, data) => postMessage({ name, blob: new Blob([data]) });
self.say = log => postMessage({ log });
onmessage = async ({ data: file }) => {
  try {
    say('Loading converter (first time takes a minute)…');
    const py = await loadPyodide(); await py.loadPackage(['numpy', 'pillow']);
    py.FS.mkdirTree('/app/convert'); py.FS.mkdir('/in');
    for (const f of ['web.py', 'extract.py', 'convert/anim2bvh.py', 'convert/anim5.py', 'convert/scene.py'])
      py.FS.writeFile('/app/' + f, await (await fetch(f, { cache: 'no-cache' })).text());
    const w = py.FS.filesystems.WORKERFS;
    if (w) py.FS.mount(w, { files: [file] }, '/in');
    else py.FS.writeFile('/in/' + file.name, new Uint8Array(await file.arrayBuffer()));
    py.globals.set('src', '/in/' + file.name);
    py.runPython(`
import sys, js; sys.path[:0] = ['/app', '/app/convert']
from pyodide.ffi import to_js
import web
result = web.run(src, lambda n, d: js.emit(n, to_js(d)), js.say)`);
    postMessage({ done: py.runPython('import json; json.dumps(result.get("AnimSequence", {}))') });
  } catch (e) { say('Stopped: ' + e.message.slice(-400)); }
};
