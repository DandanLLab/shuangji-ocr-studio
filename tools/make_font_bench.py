#!/usr/bin/env python3
"""生成浏览器端到端全字体中文单字基准：24 套内置字体 × 12 个中文单字（含雪花噪点字与形近字）。"""
import json, os
from PIL import Image, ImageDraw, ImageFont
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS=[
 ('HarmonyOS Sans SC Thin','dataset/fonts/harmonyos/HarmonyOS_SansSC_Thin.ttf',0),('HarmonyOS Sans SC Light','dataset/fonts/harmonyos/HarmonyOS_SansSC_Light.ttf',0),('HarmonyOS Sans SC Regular','dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf',0),('HarmonyOS Sans SC Medium','dataset/fonts/harmonyos/HarmonyOS_SansSC_Medium.ttf',0),('HarmonyOS Sans SC Semibold','dataset/fonts/harmonyos/HarmonyOS_SansSC_Semibold.ttf',0),('HarmonyOS Sans SC Bold','dataset/fonts/harmonyos/HarmonyOS_SansSC_Bold.ttf',0),('HarmonyOS Sans SC Black','dataset/fonts/harmonyos/HarmonyOS_SansSC_Black.ttf',0),
 ('Noto Sans SC Regular','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',2),('Noto Sans SC Bold','/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',2),('Noto Serif SC Regular','/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc',2),('AR PL UKai CN','/usr/share/fonts/truetype/arphic/ukai.ttc',0),
 ('MiSans Thin','dataset/fonts/public_extra/MiSans-Thin.ttf',0),('MiSans ExtraLight','dataset/fonts/public_extra/MiSans-ExtraLight.ttf',0),('MiSans Light','dataset/fonts/public_extra/MiSans-Light.ttf',0),('MiSans Normal','dataset/fonts/public_extra/MiSans-Normal.ttf',0),('MiSans Regular','dataset/fonts/public_extra/MiSans-Regular.ttf',0),('MiSans Medium','dataset/fonts/public_extra/MiSans-Medium.ttf',0),('MiSans Semibold','dataset/fonts/public_extra/MiSans-Semibold.ttf',0),('MiSans Demibold','dataset/fonts/public_extra/MiSans-Demibold.ttf',0),('MiSans Bold','dataset/fonts/public_extra/MiSans-Bold.ttf',0),('MiSans Heavy','dataset/fonts/public_extra/MiSans-Heavy.ttf',0),
 ('LXGW WenKai','dataset/fonts/public_extra/LXGWWenKai-Regular.ttf',0),('Smiley Sans','dataset/fonts/public_extra/SmileySans-Oblique.ttf',0),('ZCOOL XiaoWei','dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf',0),
]
CHARS=list('雪花噪点清字数入密信样证')
OUT=os.path.join(ROOT,'reports/font_bench'); os.makedirs(os.path.join(OUT,'images'),exist_ok=True)
recs=[]; k=0
for fi,(name,path,idx) in enumerate(FONTS):
    p=path if os.path.isabs(path) else os.path.join(ROOT,path)
    if not os.path.isfile(p): print('miss',name); continue
    font=ImageFont.truetype(p,76,index=idx)
    for ch in CHARS:
        im=Image.new('L',(128,128),255); d=ImageDraw.Draw(im)
        bb=d.textbbox((0,0),ch,font=font); x=(128-(bb[2]-bb[0]))/2-bb[0]; y=(128-(bb[3]-bb[1]))/2-bb[1]
        d.text((x,y),ch,fill=0,font=font)
        fn='f%03d_%04d.png'%(fi,k); fp=os.path.join(OUT,'images',fn); im.save(fp)
        recs.append({'dataset':'font_bench','id':'font-%04d'%k,'image':fp,'label':ch,'kind':'font_'+name.split()[0], 'source':name,'alias':[]}); k+=1
json.dump(recs,open(os.path.join(OUT,'manifest.json'),'w',encoding='utf-8'),ensure_ascii=False)
print('generated',len(recs),'fonts',len(FONTS))
