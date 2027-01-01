#!/usr/bin/env node
// 霜迹 OCR 工坊 · 运行时根目录定位与已安装检测（npm / Python 共用思路，零副作用）
// 作用：当本库被 npm/pip 安装到其它代码库、全局或符号链接安装时，自动定位引擎运行时资产目录
//       （api/ + web/ + model/ + tools/headless_app.mjs），并报告本机已存在的安装副本，复用而不重复安装/复制。
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const PACKAGE_ROOT = path.resolve(HERE, '..');
export const PACKAGE_VERSION = '1.1.0';
export const REGISTRY_PATHS = [
  path.join(os.homedir(), '.shuangji-ocr', 'runtime.json'),
  path.join(os.homedir(), '.config', 'shuangji-ocr', 'runtime.json')
];

export function isRuntimeRoot(dir) {
  if (!dir) return false;
  try {
    const d = path.resolve(String(dir));
    return fs.statSync(path.join(d, 'api', 'shuangji_bridge.mjs')).isFile()
      && fs.statSync(path.join(d, 'web', 'app.js')).isFile()
      && (fs.statSync(path.join(d, 'web', 'big_model_data.bin.gz')).isFile()
        || fs.statSync(path.join(d, 'web', 'big_model_data_fallback.js')).isFile()
        || fs.statSync(path.join(d, 'model', 'big_model.json')).isFile())
      && fs.statSync(path.join(d, 'tools', 'headless_app.mjs')).isFile();
  } catch (e) { return false; }
}

/** 用户数据目录：安装库后模型优化/训练数据集/导出物放这里，不写入只读的 node_modules 包目录。
 *  可用环境变量 SHUANGJI_DATA_DIR（或 SHUANGJI_HOME）改到项目内，例如 ./shuangji-data */
export function dataPaths() {
  const envDir = process.env.SHUANGJI_DATA_DIR || process.env.SHUANGJI_HOME;
  const root = envDir ? path.resolve(envDir) : path.join(os.homedir(), '.shuangji-ocr');
  return {
    root,
    datasets: path.join(root, 'datasets'),   // 训练/验证数据集（JSON/JSONL，exportDatasets 导出物、自建数据集）
    models: path.join(root, 'models'),       // 训练/优化/转换后的模型权重与专家文件
    exports: path.join(root, 'exports'),     // 导出数据集、权重清单、测试报告
    cache: path.join(root, 'cache'),         // 临时缓存/日志
    note: '可用 SHUANGJI_DATA_DIR 指定到项目目录（如 ./shuangji-data）；仓库源码开发模式仍可用项目内 dataset/ 与 model/'
  };
}

export function ensureDataDirs() {
  const d = dataPaths();
  for (const k of ['root', 'datasets', 'models', 'exports', 'cache']) {
    try { fs.mkdirSync(d[k], { recursive: true }); } catch (e) {}
  }
  return d;
}

export function readRuntimeRegistry() {
  for (const p of REGISTRY_PATHS) {
    try {
      const j = JSON.parse(fs.readFileSync(p, 'utf8'));
      if (j && j.root && isRuntimeRoot(j.root)) return { root: path.resolve(j.root), file: p, raw: j };
    } catch (e) {}
  }
  return null;
}

export function registerRuntimeRoot(root) {
  const p = root ? path.resolve(String(root)) : findRuntimeRoot();
  if (!isRuntimeRoot(p)) throw new Error('不是有效的霜迹运行时目录：' + String(root || '(未找到)'));
  for (const f of REGISTRY_PATHS) {
    try {
      fs.mkdirSync(path.dirname(f), { recursive: true });
      fs.writeFileSync(f, JSON.stringify({ package: 'shuangji-ocr-studio', version: PACKAGE_VERSION, root: p, updatedAt: new Date().toISOString() }, null, 2));
      return { ok: true, root: p, file: f };
    } catch (e) { /* 尝试下一个位置 */ }
  }
  return { ok: false, root: p, error: '无法写入运行时登记文件' };
}

function globalNodeModuleCandidates() {
  const out = [];
  const home = os.homedir();
  try {
    const g = execFileSync(process.env.npm_execpath && /node$/.test(process.env.npm_execpath) ? process.execPath : 'npm', ['root', '-g'], { encoding: 'utf8', timeout: 2500, stdio: ['ignore', 'pipe', 'ignore'] }).trim();
    if (g) out.push(g);
  } catch (e) {}
  out.push(path.join(home, '.npm-global', 'lib', 'node_modules'), '/usr/local/lib/node_modules', '/usr/lib/node_modules');
  return out;
}

/**
 * 定位运行时根目录（不安装、不复制任何东西；仅查找并复用）：
 *   1) 显式 options.root 或环境变量 SHUANGJI_ROOT
 *   2) 本包自身根目录（完整 npm 包或仓库源码）
 *   3) 共享登记文件 ~/.shuangji-ocr/runtime.json
 *   4) 当前工作目录及其祖先（含 node_modules/shuangji-ocr-studio）
 *   5) 全局 npm 目录（npm root -g 等）
 */
export function findRuntimeRoot(options = {}) {
  const tried = [];
  const test = (dir, source) => {
    if (!dir) return null;
    const p = path.resolve(String(dir));
    tried.push(p);
    if (isRuntimeRoot(p)) return { root: p, source };
    return null;
  };
  let hit = null;
  if (options.root) hit = test(options.root, 'option.root');
  if (!hit && process.env.SHUANGJI_ROOT) hit = test(process.env.SHUANGJI_ROOT, 'env.SHUANGJI_ROOT');
  if (!hit) hit = test(PACKAGE_ROOT, 'package');
  if (!hit) { const r = readRuntimeRegistry(); if (r) hit = { root: r.root, source: 'registry:' + r.file }; }
  if (!hit) {
    let cur = path.resolve(options.cwd || process.cwd());
    for (let depth = 0; depth < 10; depth++) {
      hit = test(cur, 'cwd'); if (hit) break;
      hit = test(path.join(cur, 'node_modules', 'shuangji-ocr-studio'), 'node_modules'); if (hit) break;
      hit = test(path.join(cur, 'node_modules', 'shuangji-ocr'), 'node_modules'); if (hit) break;
      const up = path.dirname(cur); if (up === cur) break; cur = up;
    }
  }
  if (!hit) {
    for (const g of globalNodeModuleCandidates()) {
      hit = test(path.join(g, 'shuangji-ocr-studio'), 'global-npm');
      if (hit) break;
    }
  }
  if (!hit) return null;
  hit.tried = tried;
  hit.packageRoot = PACKAGE_ROOT;
  return hit;
}

/** 返回运行时定位与已安装副本检测信息（供 CLI/API 查询，不执行安装）。 */
export function runtimeInfo(options = {}) {
  const hit = findRuntimeRoot(options);
  const copies = new Set();
  const add = (p) => { try { if (isRuntimeRoot(p)) copies.add(fs.realpathSync(p)); } catch (e) {} };
  add(PACKAGE_ROOT);
  if (hit) add(hit.root);
  let cur = path.resolve(options.cwd || process.cwd());
  for (let depth = 0; depth < 10; depth++) {
    add(path.join(cur, 'node_modules', 'shuangji-ocr-studio'));
    add(path.join(cur, 'node_modules', 'shuangji-ocr'));
    const up = path.dirname(cur); if (up === cur) break; cur = up;
  }
  for (const g of globalNodeModuleCandidates()) add(path.join(g, 'shuangji-ocr-studio'));
  try { const r = readRuntimeRegistry(); if (r) add(r.root); } catch (e) {}
  const installedCopies = Array.from(copies);
  return {
    package: 'shuangji-ocr-studio', version: PACKAGE_VERSION, apiVersion: '1.1.0', engineVersion: '38.3',
    packageRoot: PACKAGE_ROOT, root: hit ? hit.root : null, source: hit ? hit.source : '',
    ok: !!hit, alreadyInstalled: installedCopies.length > 0, installedCopies,
    reuseExisting: true, dataPaths: dataPaths(),
    note: '检测到已有安装/运行时直接复用，不重复安装或复制模型与数据；用户数据集/模型放 dataPaths 对应目录'
  };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const info = runtimeInfo();
  console.log(JSON.stringify(info, null, 2));
  process.exit(info.ok ? 0 : 2);
}
