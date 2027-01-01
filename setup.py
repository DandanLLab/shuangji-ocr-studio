"""霜迹 OCR 工坊 · setuptools 入口（pip install . / pip install -e . / pip wheel .）。

构建 wheel 时把当前仓库根目录写入 shuangji_ocr/_install_config.py，使 pip install . 安装到
site-packages 后仍能定位仓库内 Node 引擎与模型（同一台机器）；跨机器可用 SHUANGJI_ROOT 或
共享登记文件 ~/.shuangji-ocr/runtime.json，或直接 npm install 完整包后由运行时定位器复用。
"""
import pathlib
from setuptools import setup
from setuptools.command.build_py import build_py


class BuildPyWithRuntimeRoot(build_py):
    def run(self):
        super().run()
        root = pathlib.Path(__file__).resolve().parent
        target = pathlib.Path(self.build_lib) / "shuangji_ocr" / "_install_config.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "# 由 setup.py 在构建时生成：指向本机霜迹仓库运行时根目录\n"
            "RUNTIME_ROOT = %r\n" % str(root),
            encoding="utf-8",
        )


setup(cmdclass={"build_py": BuildPyWithRuntimeRoot})
