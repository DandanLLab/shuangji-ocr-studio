"""霜迹 OCR 工坊 · 任意目录离线训练入口（pip 安装后 `shuangji-train` 命令）。

后端训练辅助方法（不参与前端运行时；前端不加载 ddddocr/ONNX 等离线教师，Tesseract 教师默认关闭）：
  - ddddocr：离线 OCR 教师给图片打标签 → 切成单字样本 → 训练本包数据集与原型模型
  - convert：把开源 OCR 数据集（文件夹/JSONL/PaddleOCR rec/COCO/EMNIST IDX/zip）转换为本包数据集与模型
  - quick / quick-js：系统字体或 JSONL 字形特征快速训练字形原型模型
  - llm：大语言模型（LLM/VLM）辅助训练——OpenAI 兼容 /v1/chat/completions 提示词/造语料/图片打标/标签质检；
         无 API Key 或 --offline 时生成内置语料或离线请求 JSONL，再转本包数据集与模型（不联网也能用）
  - paths：查看训练工作区、数据目录、已安装的离线教师（ddddocr / onnxruntime / PIL / pytesseract）与大模型 API Key 是否配置

数据/模型输出位置统一由 `SHUANGJI_DATA_DIR`（或 `--data-dir`、`SHUANGJI_HOME`）决定，默认 `~/.shuangji-ocr`：
  datasets/ 训练数据集（imported_*/、JSONL、web_import.json）
  models/   训练/优化/转换出的模型权重
  exports/  导出报告等
可在任意当前工作目录运行；所有脚本从霜迹运行时根目录定位，不依赖 cwd。
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from ._runtime import find_runtime_root, data_paths, register_runtime_root


def _offline_teachers() -> Dict[str, Any]:
    mods = {}
    for name in ("ddddocr", "onnxruntime", "PIL", "pytesseract", "numpy"):
        try:
            mods[name] = importlib.util.find_spec(name) is not None
        except Exception:
            mods[name] = False
    exe = shutil.which("tesseract")
    mods["tesseract_cli"] = bool(exe)
    return mods


def _runtime_root() -> Path:
    root, _ = find_runtime_root()
    if root is None:
        raise SystemExit("找不到霜迹运行时：请设置 SHUANGJI_ROOT，或在仓库根目录 / 已安装的 npm 包目录运行。")
    return root


def _apply_data_dir(data_dir: Optional[str]) -> Path:
    if data_dir:
        os.environ["SHUANGJI_DATA_DIR"] = str(Path(data_dir).expanduser().resolve())
    if not (os.environ.get("SHUANGJI_DATA_DIR") or os.environ.get("SHUANGJI_HOME")):
        # 安装库默认写入用户数据目录，避免修改只读/共享的库目录
        os.environ["SHUANGJI_DATA_DIR"] = data_paths(False)["root"]
    dp = data_paths(create=True)
    return Path(dp["root"])


def _run_py(root: Path, rel_script: str, args: list) -> int:
    script = root / rel_script
    if not script.is_file():
        print("找不到训练脚本：%s" % script, file=sys.stderr)
        return 2
    env = os.environ.copy()
    env.setdefault("SHUANGJI_ROOT", str(root))
    p = subprocess.run([sys.executable, str(script)] + [str(a) for a in args], env=env)
    return p.returncode


def _run_node(root: Path, rel_script: str, args: list) -> int:
    script = root / rel_script
    if not script.is_file():
        print("找不到训练脚本：%s" % script, file=sys.stderr)
        return 2
    node = os.environ.get("SHUANGJI_NODE") or "node"
    env = os.environ.copy()
    env.setdefault("SHUANGJI_ROOT", str(root))
    try:
        p = subprocess.run([node, str(script)] + [str(a) for a in args], env=env)
    except FileNotFoundError:
        print("找不到 Node.js（%s）；quick-js 需要 Node ≥ 18" % node, file=sys.stderr)
        return 2
    return p.returncode


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="shuangji-train", description="霜迹 OCR 工坊离线训练入口（任意目录运行；后端离线教师：ddddocr / ONNX / 开源数据集）")
    ap.add_argument("--data-dir", default="", help="训练数据/模型输出目录（默认 SHUANGJI_DATA_DIR 或 ~/.shuangji-ocr）")
    ap.add_argument("--version", action="version", version="霜迹训练入口 v1.1.0（引擎 V38.3）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("paths", help="查看训练工作区、数据目录、已安装离线教师")

    p_dd = sub.add_parser("ddddocr", help="用 ddddocr 离线教师给图片/JSONL 打标签并转换训练")
    p_dd.add_argument("--src", required=True, help="图片目录或 JSONL（可在任意路径）")
    p_dd.add_argument("--name", default="ddddocr_teacher", help="数据集/模型名称")
    p_dd.add_argument("--limit", type=int, default=0, help="最多处理多少张（0=全部）")
    p_dd.add_argument("--split-mode", default="slot", choices=["slot", "auto"], help="多字切分模式")
    p_dd.add_argument("--no-web", action="store_true", help="不生成 web_import.json")
    p_dd.add_argument("--out-root", default="", help="覆盖数据集输出根目录")
    p_dd.add_argument("--model-root", default="", help="覆盖模型输出文件路径")

    p_cv = sub.add_parser("convert", help="转换开源 OCR 数据集（文件夹/JSONL/PaddleOCR/COCO/EMNIST/zip）")
    p_cv.add_argument("--src", required=True, help="开源数据包路径（目录/文件/zip）")
    p_cv.add_argument("--name", default="", help="导入包名称（默认取源目录名）")
    p_cv.add_argument("--format", default="auto", choices=["auto", "folder", "jsonl", "txt", "tsv", "csv", "coco", "idx", "web"])
    p_cv.add_argument("--max", type=int, default=0, help="最多转换多少条（0=全部）")
    p_cv.add_argument("--mode", default="both", choices=["both", "dataset", "model", "only-model"])
    p_cv.add_argument("--no-web", action="store_true")
    p_cv.add_argument("--min-count", type=int, default=1)
    p_cv.add_argument("--split-multichar", action="store_true")
    p_cv.add_argument("--split-mode", default="slot", choices=["slot", "auto"])
    p_cv.add_argument("--out-root", default="", help="覆盖数据集输出根目录")
    p_cv.add_argument("--model-root", default="", help="覆盖模型输出文件路径")

    p_q = sub.add_parser("quick", help="Python 系统字体快速训练字形原型模型")
    p_q.add_argument("--text", default="")
    p_q.add_argument("--chars-file", default="")
    p_q.add_argument("--font-cmap-only", action="store_true")
    p_q.add_argument("--selected-cmap", action="store_true")
    p_q.add_argument("--font-file", action="append", default=[])
    p_q.add_argument("--font-dir", action="append", default=[])
    p_q.add_argument("--all-faces", action="store_true")
    p_q.add_argument("--only-custom-fonts", action="store_true")
    p_q.add_argument("--limit", type=int, default=0)
    p_q.add_argument("--fonts", default="")
    p_q.add_argument("--font-group", default="", choices=["", "sans", "serif", "kai"])
    p_q.add_argument("--out", default="")
    p_q.add_argument("--name", default="快速训练 · 自定义字形模型")
    p_q.add_argument("--no-val", action="store_true")

    p_qj = sub.add_parser("quick-js", help="Node.js JSONL 字形特征快速训练原型模型")
    p_qj.add_argument("inputs", nargs="+", help="训练 JSONL 文件（可在任意路径）")
    p_qj.add_argument("--val", default="")
    p_qj.add_argument("--out", default="")
    p_qj.add_argument("--limit", type=int, default=0)
    p_qj.add_argument("--feature-size", type=int, default=20)

    p_ll = sub.add_parser("llm", help="大语言模型(LLM/VLM)辅助训练（prompt / generate-text / label-images / convert-labels / synthesize）")
    p_ll.add_argument("llm_args", nargs=argparse.REMAINDER, help="透传给 tools/llm_train_helper.py 的参数")
    return ap


def main(argv: Optional[list] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    data_root = _apply_data_dir(args.data_dir)
    root = _runtime_root()
    dp = data_paths(False)
    if args.cmd == "paths":
        print(json.dumps({
            "runtimeRoot": str(root),
            "dataDir": str(data_root),
            "dataPaths": dp,
            "offlineTeachers": _offline_teachers(),
            "llmAssist": {
                "enabled": True,
                "api": "OpenAI 兼容 /v1/chat/completions（VLM 图片打标/质检 + 文本语料生成）",
                "apiKeyEnvConfigured": bool(os.environ.get("OPENAI_API_KEY")),
                "defaultApiKeyEnv": "OPENAI_API_KEY",
                "baseUrlEnv": "OPENAI_BASE_URL",
                "offlineFallback": "无 API Key / --offline：内置语料 + 离线请求 JSONL；合成字形样本不联网",
                "entry": "shuangji-train llm prompt|generate-text|label-images|convert-labels|synthesize",
            },
            "frontendTeacherPolicy": "前端不加载 ddddocr/ONNX 等离线教师；Tesseract.js 教师默认关闭，仅浏览器显式开启且只反哺训练",
            "note": "ddddocr/ONNX/PIL/tesseract_cli 只是后端训练辅助教师；pip install ddddocr 等第三方库由 pip 自身检测，已安装不会重复安装",
        }, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "ddddocr":
        av = ["--export-src", args.src, "--name", args.name, "--limit", str(args.limit), "--split-mode", args.split_mode]
        if args.no_web: av.append("--no-web")
        if args.out_root: av += ["--out-root", args.out_root]
        if args.model_root: av += ["--model-root", args.model_root]
        return _run_py(root, "tools/ddddocr_bridge.py", av)
    if args.cmd == "convert":
        av = ["--src", args.src, "--format", args.format, "--max", str(args.max), "--mode", args.mode, "--min-count", str(args.min_count), "--split-mode", args.split_mode]
        if args.name: av += ["--name", args.name]
        if args.no_web: av.append("--no-web")
        if args.split_multichar: av.append("--split-multichar")
        if args.out_root: av += ["--out-root", args.out_root]
        if args.model_root: av += ["--model-root", args.model_root]
        return _run_py(root, "tools/convert_opensource.py", av)
    if args.cmd == "quick":
        av = ["--name", args.name]
        for k in ("text", "chars_file", "fonts", "font_group", "out"):
            v = getattr(args, k)
            if v: av += ["--" + k.replace("_", "-"), v]
        if args.font_cmap_only: av.append("--font-cmap-only")
        if args.selected_cmap: av.append("--selected-cmap")
        if args.all_faces: av.append("--all-faces")
        if args.only_custom_fonts: av.append("--only-custom-fonts")
        if args.limit: av += ["--limit", str(args.limit)]
        if args.no_val: av.append("--no-val")
        for f in args.font_file: av += ["--font-file", f]
        for d in args.font_dir: av += ["--font-dir", d]
        return _run_py(root, "tools/quick_train.py", av)
    if args.cmd == "llm":
        av = list(args.llm_args)
        if av and av[0] == "--": av = av[1:]
        if not av: av = ["--help"]
        return _run_py(root, "tools/llm_train_helper.py", av)
    if args.cmd == "quick-js":
        av = list(args.inputs)
        if args.val: av += ["--val", args.val]
        if args.out: av += ["--out", args.out]
        if args.limit: av += ["--limit", str(args.limit)]
        if args.feature_size: av += ["--feature-size", str(args.feature_size)]
        return _run_node(root, "tools/quick_train.mjs", av)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
