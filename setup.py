"""霜迹 OCR 工坊 · setuptools 入口（pip install . / pip install -e . / pip wheel .）。

非 editable 安装（wheel / pip install .）会把完整离线运行时打包进
`shuangji_ocr/_runtime_bundle/`（api/web/model/tools/backend/backend_native/config.json），
因此 wheel 拷到没有仓库源码的机器也能直接推理并启动原生后端；
同时写入 `shuangji_ocr/_install_config.py` 记录构建机仓库根，便于本机开发复用。
可设 SHUANGJI_PIP_THIN=1 构建不含运行时的薄 wheel（复用本机 npm/仓库运行时）。
"""
import os
import pathlib
import shutil
import sys

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = pathlib.Path(__file__).resolve().parent
BUNDLE_DIRS = ("api", "web", "model", "tools", "backend", "backend_native")
BUNDLE_FILES = ("config.json", "LICENSE", "README.md")
SKIP_NAMES = {"__pycache__", ".git", ".DS_Store", "node_modules", "target", "opensource"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".orig", ".tmp", ".swp")
SKIP_EXACT = {"backend/runtime_auth.json", "model/big_model.json", "backend_native/target", "model/opensource"}


def _ignore_runtime(dirpath, names):
    rel = os.path.relpath(dirpath, str(ROOT)).replace(os.sep, "/")
    out = set()
    for n in names:
        full = n if rel == "." else rel + "/" + n
        if n in SKIP_NAMES or n.startswith(".") or n.endswith(SKIP_SUFFIXES) or ".bak" in n or ".before" in n:
            out.add(n)
            continue
        if full in SKIP_EXACT or full.startswith("backend_native/target/") or full.startswith("model/opensource/"):
            out.add(n)
    return out


def _copy_or_link(src, dst):
    # 必须真实复制：硬链接会让源文件 link count > 1，导致 npm pack 在目录展开时崩溃
    shutil.copy2(src, dst)


def _copy_runtime_bundle(dest: pathlib.Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for dirname in BUNDLE_DIRS:
        src = ROOT / dirname
        if src.is_dir():
            shutil.copytree(src, dest / dirname, ignore=_ignore_runtime, copy_function=_copy_or_link, dirs_exist_ok=True)
    for filename in BUNDLE_FILES:
        src = ROOT / filename
        if src.is_file():
            shutil.copy2(src, dest / filename)


def _should_bundle() -> bool:
    if os.environ.get("SHUANGJI_PIP_THIN", "").strip().lower() in ("1", "true", "yes", "on"):
        return False
    argv = [a.lower() for a in sys.argv[1:]]
    if any(cmd in argv for cmd in ("editable_wheel", "develop", "egg_info", "sdist")):
        return False
    return True


class BuildPyWithRuntimeRoot(build_py):
    def run(self):
        super().run()
        target = pathlib.Path(self.build_lib) / "shuangji_ocr" / "_install_config.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "# 由 setup.py 在构建时生成：指向本机霜迹仓库运行时根目录（wheel 另含 _runtime_bundle）\n"
            "RUNTIME_ROOT = %r\n" % str(ROOT),
            encoding="utf-8",
        )
        if _should_bundle():
            bundle = pathlib.Path(self.build_lib) / "shuangji_ocr" / "_runtime_bundle"
            _copy_runtime_bundle(bundle)
            marker = bundle / "backend_native" / "bin" / "libshuangji_backend_native.so"
            if not marker.is_file():
                print("warning: native library not found while building wheel; install it first with `python3 install.py --native-only`", file=sys.stderr)


setup(cmdclass={"build_py": BuildPyWithRuntimeRoot})
