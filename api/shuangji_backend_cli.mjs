#!/usr/bin/env node
// 霜迹 OCR 工坊 · 后端启动命令（npm bin: shuangji-backend）
// 默认用 Python 后端在进程内通过 ctypes 加载 Rust 原生库；无 Python 时自动使用原生独立服务二进制。
// 仅监听本机回环地址，默认每次启动生成临时 API Key（--key 可固定，--no-auth 可关闭鉴权）。
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { nativeBackendInfo, backendLaunchPlan, fetchHealth, freePort } from './shuangji_native.mjs';

const HELP = `霜迹 OCR 工坊 · 后端启动器

用法：
  shuangji-backend [选项]

选项：
  --host <addr>          监听地址（默认 127.0.0.1）
  --port <port>          监听端口（默认 8787；被占用时自动改用空闲端口，也可写 0 自动选择）
  --root <dir>           运行时根目录（默认自动定位仓库/安装包）
  --engine <auto|python|native>
                         auto=有 Python 用 Python 后端加载原生库，否则原生独立服务（默认）
  --provider <auto|cpu|gpu|npu>  原生计算设备（默认 auto）
  --python <exe>         指定 Python 解释器
  --key <api-key>        指定本次后端 API Key（默认随机临时 Key）
  --no-auth              关闭 API Key 鉴权（仅建议在可信本机使用）
  --no-native            仅用 Python 后端旧逻辑，不加载原生库（调试用）
  --info                 输出运行时与原生库路径 JSON 后退出
  --json                 与 --info 相同
  --help, -h             显示帮助
  --version, -v          显示版本
`;

function portAvailable(host, port) {
  return new Promise((resolve) => {
    const s = net.createServer();
    s.once('error', () => resolve(false));
    s.once('listening', () => s.close(() => resolve(true)));
    s.listen(port, host);
  });
}

function parseArgs(argv) {
  const out = { host: '127.0.0.1', port: null, root: '', engine: 'auto', provider: '', python: '', key: '', noAuth: false, noNative: false, info: false, help: false, version: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const next = () => { if (i + 1 >= argv.length) throw new Error('选项缺少参数：' + a); return argv[++i]; };
    if (a === '--host') out.host = next();
    else if (a === '--port') out.port = Number(next());
    else if (a === '--root') out.root = next();
    else if (a === '--engine') out.engine = next();
    else if (a === '--provider') out.provider = next();
    else if (a === '--python') out.python = next();
    else if (a === '--key') out.key = next();
    else if (a === '--no-auth') out.noAuth = true;
    else if (a === '--no-native') out.noNative = true;
    else if (a === '--info' || a === '--json') out.info = true;
    else if (a === '--help' || a === '-h') out.help = true;
    else if (a === '--version' || a === '-v') out.version = true;
    else throw new Error('未知选项：' + a);
  }
  return out;
}

async function main() {
  let args;
  try { args = parseArgs(process.argv.slice(2)); }
  catch (e) { console.error(String(e.message || e) + '\n\n' + HELP); process.exitCode = 2; return; }
  if (args.help) { console.log(HELP); return; }
  if (args.version) { console.log('shuangji-backend 1.1.0'); return; }
  if (args.info) {
    console.log(JSON.stringify(nativeBackendInfo(args.root || undefined), null, 2));
    return;
  }
  const host = args.host || '127.0.0.1';
  let port = args.port;
  if (port === null) {
    port = 8787;
    if (!(await portAvailable(host, port))) port = await freePort(host);
  } else if (port === 0) {
    port = await freePort(host);
  } else if (!Number.isInteger(port) || port < 1 || port > 65535) {
    console.error('端口非法：' + args.port); process.exitCode = 2; return;
  }
  const plan = backendLaunchPlan({
    root: args.root || undefined,
    host,
    port,
    engine: args.engine,
    provider: args.provider || undefined,
    python: args.python || undefined,
    key: args.key || undefined,
    noAuth: args.noAuth,
    noNative: args.noNative,
  });
  if (plan.engine === 'native' && plan.info.binary) {
    try { fs.chmodSync(plan.info.binary, 0o755); } catch (e) {}
  }
  const shownKey = plan.noAuth ? '(已关闭鉴权)' : plan.key;
  console.log(`Shuangji native backend (${plan.engine})`);
  console.log(`Runtime root: ${plan.info.root}`);
  console.log(`Native library: ${plan.info.library || '(未找到)'}`);
  if (plan.info.binary) console.log(`Native binary: ${plan.info.binary}`);
  console.log(`URL: http://${plan.host}:${plan.port}`);
  console.log(`API Key: ${shownKey}`);
  const child = spawn(plan.command, plan.args, {
    cwd: plan.info.root,
    env: plan.env,
    stdio: 'inherit',
    windowsHide: true,
  });
  const stop = () => { try { child.kill('SIGTERM'); } catch (e) {} };
  process.on('SIGINT', () => { stop(); });
  process.on('SIGTERM', () => { stop(); });
  child.on('exit', (code, signal) => {
    if (signal) process.exit(0);
    process.exit(code === null ? 1 : code);
  });
}

function isCliEntry() {
  try {
    return !!process.argv[1] && fs.realpathSync(path.resolve(process.argv[1])) === fs.realpathSync(fileURLToPath(import.meta.url));
  } catch (e) { return false; }
}

if (isCliEntry()) {
  main().catch((e) => {
    console.error('启动失败：' + String((e && e.message) || e));
    process.exit(1);
  });
}
