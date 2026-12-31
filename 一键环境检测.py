#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹 · 一键环境检测（缺失环境自动安装）：python3 一键环境检测.py [--check]"""
import os, sys
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from env_check import run
if __name__ == '__main__':
    sys.exit(0 if run(auto_install='--check' not in sys.argv) else 1)
