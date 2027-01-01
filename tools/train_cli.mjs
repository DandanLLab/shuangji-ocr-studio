#!/usr/bin/env node
// 霜迹 OCR 工坊 · npm 安装后的训练入口（转发到 Python 训练 CLI；任意目录运行，输出到 SHUANGJI_DATA_DIR 数据目录）
// 用法：shuangji-train [--data-dir DIR] paths|ddddocr|convert|quick|quick-js ...
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { findRuntimeRoot } from '../api/shuangji_runtime.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const hit = findRuntimeRoot();
const root = (hit && hit.root) || path.resolve(HERE, '..');
const py = process.env.SHUANGJI_PYTHON || 'python3';
const code = 'import sys; sys.path.insert(0, sys.argv[1]); from shuangji_ocr.train import main; sys.exit(main(sys.argv[2:]))';
const r = spawnSync(py, ['-c', code, root, ...process.argv.slice(2)], { stdio: 'inherit', env: Object.assign({}, process.env, { SHUANGJI_ROOT: root }) });
if (r.error) { console.error('无法启动 Python（%s）：训练 CLI 需要 Python 3.8+；错误：%s', py, r.error.message); process.exit(2); }
process.exit(typeof r.status === 'number' ? r.status : 1);
