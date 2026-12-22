(() => {
  const $ = id => document.getElementById(id), make = (t, text) => Object.assign(document.createElement(t), { textContent: text || '' });
  let file;
  const go = make('button', 'Convert meshes and animations (GLB)'), status = make('p'), list = make('div');
  go.disabled = true; $('s').before(go, status, list);
  const pick = f => { if (f) { file = f; go.disabled = false; } };
  $('f').addEventListener('change', e => pick(e.target.files[0]));
  $('drop').addEventListener('drop', e => pick(e.dataTransfer.files[0]));
  go.onclick = () => {
    go.disabled = true; list.replaceChildren();
    const w = new Worker('worker.js', { type: 'module' });
    w.onerror = () => status.textContent = 'Converter failed to load or ran out of memory.';
    w.onmessage = ({ data: d }) => {
      if (d.log) status.textContent = d.log;
      if (d.blob) { const a = make('a', 'Download ' + d.name); a.href = URL.createObjectURL(d.blob); a.download = d.name; const p = make('p'); p.append(a); list.append(p); }
      if (d.done) { const r = JSON.parse(d.done); status.textContent = `Finished. Animations converted: ${r.converted || 0} of ${r.found || 0}.`; w.terminate(); go.disabled = false; }
    };
    w.postMessage(file);
  };
})();
