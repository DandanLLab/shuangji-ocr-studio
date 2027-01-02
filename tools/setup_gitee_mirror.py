#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置 GitHub 主上游 + Gitee 只读镜像（本地 git 侧）。
用法：
  python3 tools/setup_gitee_mirror.py --apply          # 写入/校正本地 remote 与默认推送上游
  python3 tools/setup_gitee_mirror.py --status         # 只查看当前 git 与镜像配置
  python3 tools/setup_gitee_mirror.py --gitee-url URL  # 临时覆盖 Gitee 地址
说明：Gitee 侧的“自动从 GitHub 同步仓库”需要在 Gitee 仓库 管理 → 仓库镜像管理 中绑定（见 docs/Gitee镜像与上游同步说明.md）。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_repo_cfg() -> dict:
    try:
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        return cfg.get("repository") or {}
    except Exception:
        return {}


def git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(ROOT), text=True, capture_output=True, check=check)


def ensure_remote(name: str, url: str, apply: bool) -> list[str]:
    msgs: list[str] = []
    r = git("remote", "get-url", name)
    cur = (r.stdout or "").strip()
    if r.returncode != 0 or not cur:
        if apply:
            g = git("remote", "add", name, url)
            msgs.append(("已添加 remote " if g.returncode == 0 else "添加 remote 失败 ") + f"{name} -> {url}" + ((" " + g.stderr.strip()) if g.returncode != 0 else ""))
        else:
            msgs.append(f"remote {name} 未配置（目标 {url}）")
    elif cur != url:
        if apply:
            g = git("remote", "set-url", name, url)
            msgs.append(("已更新 remote " if g.returncode == 0 else "更新 remote 失败 ") + f"{name}: {cur} -> {url}" + ((" " + g.stderr.strip()) if g.returncode != 0 else ""))
        else:
            msgs.append(f"remote {name} 当前 {cur}（目标 {url}）")
    else:
        msgs.append(f"remote {name} 已就绪：{cur}")
    return msgs


def main() -> int:
    ap = argparse.ArgumentParser(description="配置 GitHub 主上游 + Gitee 只读镜像（本地 git 侧）")
    ap.add_argument("--apply", action="store_true", help="实际写入本地 git 配置")
    ap.add_argument("--status", action="store_true", help="只查看状态（默认动作）")
    ap.add_argument("--gitee-url", default="", help="覆盖 config.json 中的 Gitee 仓库地址")
    a = ap.parse_args()
    cfg = load_repo_cfg()
    gh = str(cfg.get("githubGit") or "https://github.com/DandanLLab/shuangji-ocr-studio.git").rstrip("/")
    gitee = str(a.gitee_url or cfg.get("giteeGit") or "").rstrip("/")
    print("主上游 GitHub：" + gh)
    print("Gitee 镜像目标：" + (gitee or "未配置"))
    if not gitee:
        print("未找到 Gitee 地址：请先在 Gitee 创建仓库并把地址写入 config.json[repository].giteeGit，或传 --gitee-url。")
    msgs: list[str] = []
    msgs += ensure_remote("origin", gh, a.apply)
    if gitee:
        msgs += ensure_remote("gitee", gitee, a.apply)
    if a.apply:
        # 强制本地默认只推 GitHub 主上游；Gitee 作为只读镜像不参与默认 push
        for k, v in [
            ("remote.pushDefault", "origin"),
            ("branch.master.remote", "origin"),
            ("branch.master.merge", "refs/heads/master"),
            ("remote.origin.mirror", "false"),
            ("remote.gitee.mirror", "false"),
            ("remote.gitee.skipDefaultUpdate", "true"),
        ]:
            g = git("config", k, v)
            msgs.append(("已设置 " if g.returncode == 0 else "设置失败 ") + f"{k}={v}" + ((" " + g.stderr.strip()) if g.returncode != 0 else ""))
    for m in msgs:
        print(m)
    if a.apply:
        print("本地 Git 已按“GitHub 主上游、Gitee 只读镜像”配置；日常只需 git push origin master。")
    print("Gitee 自动同步（需在 Gitee 网页一次性绑定）：仓库 管理 → 仓库镜像管理 → 添加镜像 → 镜像方向 Pull → 选择 GitHub DandanLLab/shuangji-ocr-studio → GitHub 私人令牌（repo + admin:repo_hook）→ 勾选“自动从 GitHub 同步仓库”。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
