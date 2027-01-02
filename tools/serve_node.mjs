#!/usr/bin/env node
// Shuangji OCR Studio - fallback static frontend server for Node.js only
// (no Python available; frontend recognition works offline, backend APIs do not).
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { exec } from 'node:child_process';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const INDEX_URL_PATH = '/%E9%9C%9C%E8%BF%B9.html';
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gz': 'application/gzip',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
};

// Accept the same common flags as start.py (e.g. --port 8790 or a bare port).
// Other flags are ignored: only the static frontend is served here.
function parsePort(argv) {
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--port' && /^\d+$/.test(argv[i + 1] || '')) return Number(argv[i + 1]);
    if (/^\d+$/.test(arg)) return Number(arg);
  }
  return Number(process.env.PORT || 8787);
}

const start = parsePort(process.argv.slice(2));
let port = start;

function listen(p) {
  return new Promise((resolve, reject) => {
    const server = http.createServer(handler);
    server.once('error', reject);
    server.listen(p, '127.0.0.1', () => resolve(server));
  });
}

function handler(req, res) {
  try {
    const url = new URL(req.url, 'http://127.0.0.1');
    let rel = decodeURIComponent(url.pathname);
    if (rel === '/') rel = '/霜迹.html';
    const file = path.resolve(ROOT, '.' + rel);
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404);
      return res.end('404 Not Found');
    }
    const ext = path.extname(file).toLowerCase();
    res.writeHead(200, {
      'Content-Type': MIME[ext] || 'application/octet-stream',
      'Cache-Control': 'no-cache',
    });
    fs.createReadStream(file).pipe(res);
  } catch (error) {
    res.writeHead(500);
    res.end('500 Internal Server Error');
  }
}

let server = null;
for (let p = start; p < start + 80; p++) {
  try {
    server = await listen(p);
    port = p;
    break;
  } catch {}
}
if (!server) {
  console.error('No free port available.');
  process.exit(1);
}

const url = `http://127.0.0.1:${port}${INDEX_URL_PATH}`;
console.log(`Shuangji frontend-only server (Node.js) is running: ${url}`);
console.log('Python not found: frontend offline recognition is available; backend training/merge APIs are unavailable.');
console.log('Press Ctrl+C to stop.');
const cmd =
  process.platform === 'win32'
    ? `start "" "${url}"`
    : process.platform === 'darwin'
      ? `open "${url}"`
      : `xdg-open "${url}"`;
exec(cmd, () => {});
