#!/usr/bin/env node
// 霜迹 OCR 工坊 · 原生后端启动与探测（Node 侧）
// 原生库位于 <运行时>/backend_native/bin/；既有 Python 后端通过 ctypes 进程内加载它，
// 也可直接运行原生独立服务二进制。两种方式都只监听本机回环地址，默认自动生成临时 API Key。
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { findRuntimeRoot, runtimeInfo } from './shuangji_runtime.mjs';

const LIB_NAMES = ['libshuangji_backend_native.so', 'libshuangji_backend_native.dylib', 'shuangji_backend_native.dll'];
const BIN_NAMES = ['shuangji-backend-native', 'shuangji-backend-native.exe'];

function firstExisting(paths) {
  for (const p of paths) {
    try { if (p && fs.statSync(p).isFile()) return p; } catch (e) {}
  }
  return '';
}

export function resolveBackendRoot(root) {
  const hit = findRuntimeRoot(root ? { root } : {});
  if (hit && hit.root) return hit.root;
  if (root) return path.resolve(String(root));
  const info = runtimeInfo();
  return info.root || '';
}

export function nativeBackendInfo(root) {
  const rootDir = resolveBackendRoot(root);
  if (!rootDir) {
    return { ok: false, root: '', error: '找不到霜迹运行时目录（请设置 SHUANGJI_ROOT 或从仓库/安装包运行）' };
  }
  const lib = firstExisting([
    process.env.SHUANGJI_NATIVE_LIB || '',
    ...LIB_NAMES.map((n) => path.join(rootDir, 'backend_native', 'bin', n)),
    ...LIB_NAMES.filter((n) => n.endsWith('.so') || n.endsWith('.dylib')).map((n) => path.join(rootDir, 'backend_native', 'target', 'release', n)),
  ]);
  const binary = firstExisting(BIN_NAMES.map((n) => path.join(rootDir, 'backend_native', 'bin', n)));
  const pythonServer = firstExisting([path.join(rootDir, 'backend', 'server.py')]);
  const nativeRuntime = firstExisting([path.join(rootDir, 'backend', 'native_runtime.py')]);
  const config = firstExisting([path.join(rootDir, 'config.json')]);
  return {
    ok: !!(lib || binary) && !!(pythonServer || binary),
    root: rootDir,
    library: lib,
    binary,
    pythonServer,
    nativeRuntime,
    config,
    nativeAvailable: !!lib || !!binary,
    engine: lib && pythonServer ? 'python-ctypes-native-lib' : (binary ? 'native-standalone' : ''),
    platform: process.platform + '-' + process.arch,
    error: (!lib && !binary) ? '未找到原生库或原生服务二进制（backend_native/bin/）' : '',
  };
}

export function findPythonCommand(preferred) {
  const candidates = [];
  if (preferred) candidates.push([preferred, []]);
  if (process.env.SHUANGJI_PYTHON) candidates.push([process.env.SHUANGJI_PYTHON, []]);
  if (process.platform === 'win32') {
    candidates.push(['py', ['-3']]);
    candidates.push(['python', []]);
    candidates.push(['python3', []]);
  } else {
    candidates.push(['python3', []]);
    candidates.push(['python', []]);
  }
  for (const [cmd, prefix] of candidates) {
    try {
      const r = spawnSync(cmd, [...prefix, '-c', 'import sys; print(sys.version_info[0])'], { encoding: 'utf8', timeout: 4000 });
      if (r.status === 0 && String(r.stdout || '').trim().startsWith('3')) return { cmd, prefix };
    } catch (e) {}
  }
  return null;
}

export function freePort(host = '127.0.0.1') {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, host, () => {
      const addr = srv.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
  });
}

export function backendLaunchPlan(options = {}) {
  const info = nativeBackendInfo(options.root);
  if (!info.root) throw new Error(info.error || '找不到运行时目录');
  const host = String(options.host || '127.0.0.1');
  const port = options.port ? Number(options.port) : 0;
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error('端口非法：' + options.port);
  const noAuth = options.noAuth === true;
  const key = noAuth ? '' : String(options.key || process.env.SHUANGJI_BACKEND_KEY || crypto.randomBytes(24).toString('base64url'));
  const provider = String(options.provider || process.env.SHUANGJI_ACCEL_PROVIDER || 'auto');
  const py = options.engine === 'native' ? null : findPythonCommand(options.python);
  let engine = String(options.engine || 'auto');
  if (engine === 'auto') engine = (info.pythonServer && py) ? 'python' : 'native';
  if (engine === 'python') {
    if (!info.pythonServer) throw new Error('未找到 backend/server.py：' + info.root);
    if (!py) {
      if (info.binary) engine = 'native';
      else throw new Error('未找到 Python 3 与原生服务二进制，无法启动后端');
    }
  }
  if (engine === 'native' && !info.binary) {
    throw new Error('未找到原生服务二进制 backend_native/bin/shuangji-backend-native（当前平台 ' + info.platform + '；请先在源码仓库运行 python3 install.py --native-only 构建）');
  }
  const env = Object.assign({}, process.env, {
    SHUANGJI_ROOT: info.root,
    SHUANGJI_NATIVE_BACKEND: options.noNative ? '0' : '1',
    SHUANGJI_ACCEL_PROVIDER: provider,
  });
  if (key) env.SHUANGJI_API_KEY = key;
  else delete env.SHUANGJI_API_KEY;
  if (noAuth) env.SHUANGJI_AUTH_DISABLED = '1';
  else delete env.SHUANGJI_AUTH_DISABLED;

  if (engine === 'python') {
    const args = [...py.prefix, info.pythonServer, '--host', host, '--port', String(port)];
    if (noAuth) args.push('--no-auth'); else args.push('--api-key', key);
    return { info, engine: 'python', command: py.cmd, args, env, host, port, key, noAuth, url: '' };
  }
  const args = ['--host', host, '--port', String(port), '--root', info.root];
  if (provider && provider !== 'auto') args.push('--provider', provider);
  if (!noAuth && key) args.push('--api-key', key);
  return { info, engine: 'native', command: info.binary, args, env, host, port, key, noAuth, url: '' };
}

function checkHealthPayload(engine, h) {
  if (!h || h.ok !== true) return false;
  if (engine === 'python') {
    return !!(h.native_backend && h.native_backend.available === true);
  }
  return String(h.service || '').includes('native') || h.runtime === 'native' || h.model_loaded === true || h.engine === 'native-rust-sjrp-v1';
}

export async function fetchHealth(url, headers, timeoutMs = 1500) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch(url.replace(/\/+$/, '') + '/api/health', { headers: headers || {}, signal: ctrl.signal });
    if (!r.ok) return null;
    return await r.json();
  } catch (e) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export async function startNativeBackend(options = {}) {
  const host = String(options.host || '127.0.0.1');
  const port = options.port && Number(options.port) !== 0 ? Number(options.port) : await freePort(host);
  const plan = backendLaunchPlan(Object.assign({}, options, { host, port }));
  const logLines = [];
  const keepLog = (buf) => {
    for (const line of String(buf).split(/\r?\n/)) {
      if (line.trim()) {
        logLines.push(line.trim());
        if (logLines.length > 60) logLines.shift();
      }
    }
  };
  const child = spawn(plan.command, plan.args, {
    cwd: plan.info.root,
    env: plan.env,
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  });
  child.stdout.on('data', keepLog);
  child.stderr.on('data', keepLog);
  let exited = false;
  let exitInfo = null;
  child.on('exit', (code, signal) => { exited = true; exitInfo = { code, signal }; });
  const url = `http://${host}:${port}`;
  const headers = plan.key ? { 'X-API-Key': plan.key } : {};
  const timeoutMs = Number(options.timeoutMs || 30000);
  const deadline = Date.now() + timeoutMs;
  let health = null;
  while (Date.now() < deadline) {
    if (exited) {
      throw new Error(`原生后端提前退出（code=${exitInfo && exitInfo.code}, signal=${exitInfo && exitInfo.signal}）：${logLines.slice(-6).join(' | ')}`);
    }
    health = await fetchHealth(url, headers, Math.min(1500, Math.max(300, deadline - Date.now())));
    if (health && checkHealthPayload(plan.engine, health)) break;
    await new Promise((r) => setTimeout(r, 160));
  }
  if (!health || !checkHealthPayload(plan.engine, health)) {
    try { child.kill('SIGTERM'); } catch (e) {}
    let detail = logLines.slice(-8).join(' | ');
    if (health && plan.engine === 'python' && health.native_backend && health.native_backend.error) detail = 'native_backend.error=' + health.native_backend.error + '; ' + detail;
    throw new Error(`原生后端启动未就绪（engine=${plan.engine}, ${timeoutMs}ms）：${detail || 'no output'}`);
  }
  let stopped = false;
  const handle = {
    url,
    host,
    port,
    key: plan.key,
    engine: plan.engine,
    root: plan.info.root,
    library: plan.info.library,
    binary: plan.info.binary,
    pid: child.pid,
    health,
    logs() { return logLines.slice(); },
    info() { return nativeBackendInfo(plan.info.root); },
    stop() {
      if (stopped) return;
      stopped = true;
      try { child.kill('SIGTERM'); } catch (e) {}
      const t = setTimeout(() => { try { child.kill('SIGKILL'); } catch (e) {} }, 1500);
      try { t.unref && t.unref(); } catch (e) {}
    },
    child,
  };
  return handle;
}

if (process.argv[1] && fs.realpathSync(path.resolve(process.argv[1])) === fs.realpathSync(fileURLToPath(import.meta.url))) {
  const info = nativeBackendInfo(process.argv[2] || undefined);
  console.log(JSON.stringify(info, null, 2));
  process.exit(info.ok ? 0 : 2);
}
