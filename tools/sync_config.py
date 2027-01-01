#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把根目录 config.json 同步为 web/config.js，保证离线前端与后端使用同一份配置。"""
import json, os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cfg=json.load(open(os.path.join(ROOT,'config.json'),encoding='utf-8'))
# 安全：绝不把服务器端 API Key/密钥写进前端配置文件
try:
    if isinstance(cfg.get('backend'), dict) and isinstance(cfg['backend'].get('auth'), dict):
        cfg['backend']['auth'].pop('apiKey', None)
        cfg['backend']['auth']['apiKeyConfigured'] = bool(((json.load(open(os.path.join(ROOT,'config.json'),encoding='utf-8')).get('backend') or {}).get('auth') or {}).get('apiKey'))
except Exception: pass
with open(os.path.join(ROOT,'web','config.js'),'w',encoding='utf-8') as f:
    f.write('// 由根目录 config.json 同步生成（python3 tools/sync_config.py），file:// 离线可用\nwindow.__SHUANGJI_CONFIG__ = ')
    json.dump(cfg,f,ensure_ascii=False,indent=2); f.write(';\n')
print('已同步 web/config.js')
