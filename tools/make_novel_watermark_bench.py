#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成小说长文本 + 半透明水印 + 截图样式水印的诚实识图基准。"""
import os, json
from PIL import Image, ImageDraw, ImageFont
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OUT=os.path.join(ROOT,'reports/novel_watermark_bench'); IMG=os.path.join(OUT,'images'); os.makedirs(IMG,exist_ok=True)
FONTS=[('harmony_regular','dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'),('misans_regular','dataset/fonts/public_extra/MiSans-Regular.ttf'),('lxgw_wenkai','dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),('zcool_xiaowei','dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf')]
NOVELS=[
 '夜色渐深，青石巷里的灯笼被风吹得轻轻摇晃，少年握紧手中的旧剑，沿着石阶一步一步走向城门，他知道今夜之后再无退路。',
 '山雨欲来，江面上的乌篷船缓缓靠岸，船夫压低斗笠，把一封没有署名的信递给了等在渡口的白衣女子，低声说了一句小心。',
]
items=[]
def render(text, font, wm, screenshot, name, fid, tid):
    size=38; f=ImageFont.truetype(font,size)
    tmp=Image.new('RGB',(10,10)); d=ImageDraw.Draw(tmp); bb=d.textbbox((0,0),text,font=f); tw,th=bb[2]-bb[0],bb[3]-bb[1]
    padL,padR,padT,padB=48,48,46,40
    W=min(1400,tw+padL+padR)
    # if too long shrink font to fit 1360
    if tw+padL+padR>1400:
        size=int(size*1360/(tw+padL+padR)); f=ImageFont.truetype(font,size); bb=d.textbbox((0,0),text,font=f); tw,th=bb[2]-bb[0],bb[3]-bb[1]
    top=screenshot*84
    H=top+th+padT+padB
    im=Image.new('RGB',(W,H),'white'); dr=ImageDraw.Draw(im)
    if screenshot:
        dr.rectangle([0,0,W,top-6],fill=(235,244,255)); dr.rectangle([0,0,W,8],fill=(64,158,255))
        dr.ellipse([24,22,76,74],fill=(64,158,255)); dr.text((100,30),'聊天截图 · 小说分享',font=ImageFont.truetype(font,22),fill=(60,80,110))
    dr.text((padL-bb[0],top+padT-bb[1]),text,font=f,fill=(20,20,20))
    if wm:
        wm_layer=Image.new('RGBA',(W,H),(0,0,0,0)); wd=ImageDraw.Draw(wm_layer); wf=ImageFont.truetype(font,22)
        for y in range(-20,H+120,110):
            for x in range(-40,W+160,260):
                wd.text((x,y),'版权所有 仅供测试',font=wf,fill=(120,120,120,52))
        im=Image.alpha_composite(im.convert('RGBA'),wm_layer).convert('RGB')
    p=os.path.join(IMG,name); im.save(p)
    items.append({'dataset':'novel_watermark','id':f'{fid}__{tid}','label':text,'image':p,'font':FONTS and None,'font_id':fid,'size':[W,H]})
for fid,rel in FONTS:
    fp=os.path.join(ROOT,rel)
    for ti,text in enumerate(NOVELS):
        render(text,fp,True,False,f'{fid}__novel_wm_{ti}.png',fid,f'novel_wm_{ti}')
        render(text,fp,True,True,f'{fid}__shot_wm_{ti}.png',fid,f'shot_wm_{ti}')
        render(text,fp,False,True,f'{fid}__shot_clean_{ti}.png',fid,f'shot_clean_{ti}')
json.dump(items,open(os.path.join(OUT,'manifest.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
print('generated',len(items))
