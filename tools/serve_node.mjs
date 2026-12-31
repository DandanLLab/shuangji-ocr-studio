#!/usr/bin/env node
// 霜迹 · 无 Python 但有 Node.js 的应急静态服务器（纯前端离线识别；后端训练仍需 Python）
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url'; import { exec } from 'node:child_process';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const MIME = { '.html':'text/html; charset=utf-8', '.js':'application/javascript; charset=utf-8', '.mjs':'application/javascript; charset=utf-8', '.css':'text/css; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.webp':'image/webp', '.gz':'application/gzip', '.svg':'image/svg+xml', '.ico':'image/x-icon', '.woff2':'font/woff2', '.ttf':'font/ttf' };
let start = Number(process.argv[2] || process.env.PORT || 8787), port = start;
function listen(p){ return new Promise((res, rej) => { const s = http.createServer(handler); s.once('error', rej); s.listen(p, '127.0.0.1', () => res(s)); }); }
function handler(req, res){
  try {
    const u = new URL(req.url, 'http://127.0.0.1');
    let rel = decodeURIComponent(u.pathname); if (rel === '/') rel = '/霜迹.html';
    const file = path.resolve(ROOT, '.' + rel);
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || !fs.statSync(file).isFile()){ res.writeHead(404); return res.end('404 Not Found'); }
    const ext = path.extname(file).toLowerCase();
    res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream', 'Cache-Control': 'no-cache' });
    fs.createReadStream(file).pipe(res);
  } catch (e) { res.writeHead(500); res.end('500'); }
}
let server = null;
for (let p = start; p < start + 80; p++){ try { server = await listen(p); port = p; break; } catch {} }
if (!server){ console.error('没有可用端口'); process.exit(1); }
const url = `http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html`;
console.log(`霜迹纯前端服务器（Node.js）已启动：${url}\n未检测到 Python：仅纯前端离线识别可用，后端训练/合并接口不可用；Ctrl+C 退出`);
const cmd = process.platform === 'win32' ? `start "" "${url}"` : process.platform === 'darwin' ? `open "${url}"` : `xdg-open "${url}"`;
exec(cmd, () => {});
