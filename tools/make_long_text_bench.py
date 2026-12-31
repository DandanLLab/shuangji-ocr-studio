#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用包内字体文件生成特殊字体长文本图片，用于长句诚实基准。"""
import os, json
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'reports/long_text_bench'); IMG = os.path.join(OUT, 'images'); os.makedirs(IMG, exist_ok=True)
FONTS = [
 ('harmony_black','dataset/fonts/harmonyos/HarmonyOS_SansSC_Black.ttf'),
 ('harmony_thin','dataset/fonts/harmonyos/HarmonyOS_SansSC_Thin.ttf'),
 ('harmony_bold','dataset/fonts/harmonyos/HarmonyOS_SansSC_Bold.ttf'),
 ('misans_heavy','dataset/fonts/public_extra/MiSans-Heavy.ttf'),
 ('misans_thin','dataset/fonts/public_extra/MiSans-Thin.ttf'),
 ('smiley_oblique','dataset/fonts/public_extra/SmileySans-Oblique.ttf'),
 ('zcool_xiaowei','dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf'),
 ('lxgw_wenkai','dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
]
TEXTS = [
 ('t1','大家好，这是一个测试，我们正在验证中文长句识别效果。'),
 ('t2','霜迹文字识别工坊支持离线识别、字体训练与基准测试，2026年12月31日。'),
 ('t3','The quick brown fox jumps over 13 lazy dogs. 你好世界！'),
 ('t4','这是一个长句子测试：识别结果需要逐字准确，不能漏字，也不能多字。'),
]
items=[]
for fid, rel in FONTS:
    fp=os.path.join(ROOT, rel)
    if not os.path.exists(fp): print('missing font', rel); continue
    for tid, text in TEXTS:
        size=44; font=ImageFont.truetype(fp,size)
        tmp=Image.new('RGB',(10,10)); d=ImageDraw.Draw(tmp); bb=d.textbbox((0,0),text,font=font)
        tw,th=bb[2]-bb[0],bb[3]-bb[1]
        W=tw+80; H=th+60
        if W>1500:
            size=int(size*1500/W); font=ImageFont.truetype(fp,size); bb=d.textbbox((0,0),text,font=font); tw,th=bb[2]-bb[0],bb[3]-bb[1]; W=tw+80; H=th+60
        im=Image.new('RGB',(W,H),'white'); dr=ImageDraw.Draw(im)
        dr.text((40-bb[0],30-bb[1]),text,font=font,fill=(20,20,20))
        name=f'{fid}__{tid}.png'; path=os.path.join(IMG,name); im.save(path)
        items.append({'dataset':'long_text_font','id':f'{fid}__{tid}','label':text,'image':path,'font':rel,'font_id':fid,'size':[W,H]})
json.dump(items,open(os.path.join(OUT,'manifest.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
print('generated',len(items),OUT)
