#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练/数据集/模型输出目录解析（仓库模式与安装库模式通用）。

规则：
  - 设置 SHUANGJI_DATA_DIR（或 SHUANGJI_HOME）= 任意目录：训练产物写到 <DATA_DIR>/datasets 与 <DATA_DIR>/models
    （与 api/shuangji_runtime.mjs dataPaths()、shuangji_ocr._runtime.data_paths() 完全一致），可在任意 cwd 运行。
  - 未设置：保持仓库开发兼容，使用仓库内 dataset/ 与 model/。
"""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def data_root():
    env = os.environ.get("SHUANGJI_DATA_DIR") or os.environ.get("SHUANGJI_HOME")
    return pathlib.Path(env).expanduser().resolve() if env else None


def workspace(create=True):
    env_root = data_root()
    if env_root is not None:
        root = env_root
        datasets = root / "datasets"
        models = root / "models"
    else:
        root = ROOT
        datasets = root / "dataset"
        models = root / "model"
    if create:
        for d in (root, datasets, models):
            try:
                d.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
    return {"root": str(root), "datasets": str(datasets), "models": str(models), "mode": "data_dir" if env_root is not None else "repo"}


def resolve_input(p):
    """相对路径：先按当前工作目录解析，存在则用；否则回退仓库根目录（兼容旧用法）。"""
    if not p:
        return p
    pp = pathlib.Path(p).expanduser()
    if pp.is_absolute():
        return str(pp)
    if pp.exists():
        return str(pp.resolve())
    alt = ROOT / pp
    if alt.exists():
        return str(alt)
    return str(pp.resolve())
