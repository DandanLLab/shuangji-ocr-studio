#!/usr/bin/env python3
"""形近字专项浏览器端到端基准：20 组常见形近字 × 6 套代表字体 = 120 条。"""
import json, os
from PIL import Image, ImageDraw, ImageFont
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS=[('HarmonyOS_SansSC_Regular','dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf',0),('HarmonyOS_SansSC_Bold','dataset/fonts/harmonyos/HarmonyOS_SansSC_Bold.ttf',0),('LXGWWenKai','dataset/fonts/public_extra/LXGWWenKai-Regular.ttf',0),('MiSans-Regular','dataset/fonts/public_extra/MiSans-Regular.ttf',0),('SmileySans-Oblique','dataset/fonts/public_extra/SmileySans-Oblique.ttf',0),('ZCOOLXiaoWei','dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf',0)]
CHARS=list('己已巳未末日曰人入千干于土士大太犬木本')
OUT=os.path.join(ROOT,'reports/similar_bench'); os.makedirs(os.path.join(OUT,'images'),exist_ok=True)
recs=[]; k=0
for fi,(name,path,idx) in enumerate(FONTS):
    font=ImageFont.truetype(os.path.join(ROOT,path),76,index=idx)
    for ch in CHARS:
        im=Image.new('L',(128,128),255); d=ImageDraw.Draw(im)
        bb=d.textbbox((0,0),ch,font=font); d.text(((128-(bb[2]-bb[0]))/2-bb[0],(128-(bb[3]-bb[1]))/2-bb[1]),ch,fill=0,font=font)
        fp=os.path.join(OUT,'images','s%03d_%04d.png'%(fi,k)); im.save(fp)
        recs.append({'dataset':'similar_bench','id':'similar-%04d'%k,'image':fp,'label':ch,'kind':'similar','source':name}); k+=1
json.dump(recs,open(os.path.join(OUT,'manifest.json'),'w',encoding='utf-8'),ensure_ascii=False)
print('generated',len(recs))
