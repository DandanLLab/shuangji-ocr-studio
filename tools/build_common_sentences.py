#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成独立模块：dataset/common_sentences/ 常见句子校对数据集 + web/builtin_sentences_data.js"""
import json, os, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = [
 ("问候","你好","你号"),("问候","大家好","大加好"),("问候","大家好，这是一个测试","大加好,这是一个测试"),
 ("测试","这是一个测试","这个是一个侧试"),("问候","早上好","早上号"),("问候","晚上好","晚上号"),("问候","好久不见","好九不见"),
 ("礼貌","谢谢","谢射"),("礼貌","不客气","不客汽"),("礼貌","对不起","对不器"),("礼貌","没关系","没关糸"),("礼貌","不客气，请稍等","不客汽，请稍等"),
 ("礼貌","辛苦了","幸苦了"),("礼貌","欢迎光临","欢迎光林"),("礼貌","感谢您的支持","感谢您的支特"),("礼貌","抱歉给您带来不便","报歉给您带来不便"),
 ("日常","今天天气很好","今天天气狠好"),("日常","我们明天见","我们明夭见"),("日常","请稍等一下","请稍等一夏"),("日常","请问有什么可以帮您","请问有什么可以帮您"),
 ("日常","正在处理中，请稍候","正在处理中，请稍后"),("日常","识别成功","识别成攻"),("日常","操作失败，请重试","操作失败，请重拭"),
 ("工作","会议纪要已发送","会议纪耍已发送"),("工作","文件已保存","文件己保存"),("工作","请查收附件","请查收附见"),("工作","数据已同步","数据已同部"),
 ("工作","模型加载完成","模型加载完城"),("工作","识别结果已更新","识别结杲已更新"),("工作","没有找到相关结果","没有找到相关结杲"),
 ("生活","祝你生活愉快","祝你生活偷快"),("生活","一路平安","一路平按"),("生活","注意安全","注意安权"),("生活","记得按时吃饭","记得按时吃饭"),
 ("提醒","订单已提交成功","订单已提胶成功"),("提醒","请确认收货地址","请确认收获地址"),("提醒","验证码已发送","验证码已发送"),("提醒","网络连接失败","网络连按失败"),
 ("校对","己所不欲，勿施于人","已所不欲，勿施于人"),("校对","再接再厉","再接再励"),("校对","一如既往","一如即往"),("校对","迫不及待","迫不急待"),
 ("校对","按部就班","按步就班"),("校对","川流不息","穿流不息"),("校对","张灯结彩","张灯结采"),("校对","走投无路","走头无路"),
]
entries=[]
for i,(cat,text,wrong) in enumerate(S,1):
    entries.append({"id":f"sent-{i:03d}","type":"sentence","category":"sentence_proof","topic":cat,"text":text,"wrong_variants":[wrong] if isinstance(wrong,str) else wrong,"char_count":len(text),"tags":["常见句子",cat,"校对"],"source":"common_sentences_v1"})
os.makedirs(os.path.join(ROOT,'dataset','common_sentences'),exist_ok=True)
with open(os.path.join(ROOT,'dataset','common_sentences','dataset.jsonl'),'w',encoding='utf-8') as f:
    for e in entries: f.write(json.dumps(e,ensure_ascii=False)+'\n')
meta={"name":"常见句子校对数据集","format":"shuangji-common-sentences","version":1,"count":len(entries),"categories":sorted(set(e['topic'] for e in entries)),"description":"常见句子 + 常见形近/错字变体，用于识别后校对、常见句自动纠错与数据集独立模块管理","generated_at":time.strftime('%Y-%m-%d %H:%M:%S'),"entries":entries}
json.dump(meta,open(os.path.join(ROOT,'dataset','common_sentences','manifest.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=2)
open(os.path.join(ROOT,'dataset','common_sentences','schema.json'),'w',encoding='utf-8').write(json.dumps({"fields":{"id":"唯一ID","type":"固定 sentence","text":"标准正确句子","wrong_variants":["常见识别错句"],"topic":"分类","tags":[]}},ensure_ascii=False,indent=2))
open(os.path.join(ROOT,'dataset','common_sentences','README.md'),'w',encoding='utf-8').write("# 常见句子校对数据集（独立模块）\n\n- 位置：`dataset/common_sentences/`，不与其他数据集混放。\n- `dataset.jsonl`：每行一条 `{id,type,topic,text,wrong_variants,...}`。\n- 用途：识别结果校对（命中 wrong_variants 时提示标准句子）、常见句快速填框、扩充语料。\n- 重新生成：`python3 tools/build_common_sentences.py`，同步生成 `web/builtin_sentences_data.js` 并默认加载到前端独立数据集「常见句子 · 校对数据集（独立）」。\n")
open(os.path.join(ROOT,'web','builtin_sentences_data.js'),'w',encoding='utf-8').write('window.__SHUANGJI_COMMON_SENTENCES__ = '+json.dumps(meta,ensure_ascii=False)+';\n')
print('常见句子校对数据集：',len(entries),'条 → dataset/common_sentences/ 与 web/builtin_sentences_data.js')
