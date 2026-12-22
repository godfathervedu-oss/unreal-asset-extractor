#!/usr/bin/env node
// Usage: node cli.mjs project.zip [out.zip]   Prints a JSON summary.
import fs from 'node:fs'; import * as zip from '@zip.js/zip.js';
const [src, out = 'extracted.zip'] = process.argv.slice(2);
if (!src) { console.error('Usage: node cli.mjs project.zip [out.zip]'); process.exit(2); }
zip.configure({ useWebWorkers: false });
const html = fs.readFileSync(new URL('./index.html', import.meta.url), 'utf8');
const js = html.split('<script>').pop().split('</script>')[0];
const els = {}, $ = id => els[id] ||= { textContent: id == 'script' ? fs.readFileSync(new URL('./ue_export_all.py', import.meta.url), 'utf8') : '', replaceChildren() {} };
let blob;
const doc = { getElementById: $, createElement: () => ({ click() {}, insertCell: () => ({}) }) };
const app = new Function('zip', 'document', 'window', 'URL', js + ';return{scan,save,plan:()=>plan}')(zip, doc, {}, { createObjectURL: b => (blob = b, '') });
const file = await fs.openAsBlob(src); file.name = src.split(/[\\/]/).pop();
await app.scan(file);
if (!app.plan().length) { console.error($('s').textContent || 'No files found'); process.exit(1); }
await app.save();
if (!blob) { console.error($('s').textContent); process.exit(1); }
fs.writeFileSync(out, Buffer.from(await blob.arrayBuffer()));
const groups = {}; for (const x of app.plan()) groups[x.group] = (groups[x.group] || 0) + 1;
console.log(JSON.stringify({ output: out, files: app.plan().length, result: $('s').textContent, groups }, null, 1));
