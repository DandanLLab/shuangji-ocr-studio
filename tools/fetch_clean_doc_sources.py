#!/usr/bin/env python3
"""抓取并清洗公版中文文本，生成干净文档语料来源。

只写入 dataset/clean_doc_corpus/sources/（纯文本 + manifest.json）。
互联网仓库只作为文本搬运来源；入库的是公版古籍正文，不含版权作品。
用法：
    python3 tools/fetch_clean_doc_sources.py
    python3 tools/fetch_clean_doc_sources.py --offline-dir /tmp/china-literary
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dataset" / "clean_doc_corpus" / "sources"

COMMIT_CN = "35ad7f8201cf7dac46fc5dbe762f58391055554a"
COMMIT_DD = "5c984434667fb89f1d88fde3cefb70c9176b584a"
RAW_CN = "https://raw.githubusercontent.com/hunterhug/china-literary/" + COMMIT_CN + "/"
RAW_DD = "https://raw.githubusercontent.com/kwezdj123/DAODEJING/" + COMMIT_DD + "/"

NOVELS = [
    {
        "id": "xiyouji",
        "title": "西游记",
        "author": "吴承恩",
        "dynasty": "明",
        "file": "xiyouji.txt",
        "repo": "https://github.com/hunterhug/china-literary",
        "train_chapters": ["第一回　灵根育孕源流出　心性修持大道生-原文.html"],
        "eval_chapters": ["第二回　悟彻菩提真妙理　断魔归本合元神-原文.html"],
        "dir": "西游记/原文版西游记/",
    },
    {
        "id": "shuihu",
        "title": "水浒传",
        "author": "施耐庵",
        "dynasty": "明",
        "file": "shuihu.txt",
        "repo": "https://github.com/hunterhug/china-literary",
        "train_chapters": ["第一回 张天师祈禳瘟疫 洪太尉误走妖魔-原文.html"],
        "eval_chapters": ["第二回 王教头私走延安府 九纹龙大闹史家村-原文.html"],
        "dir": "水浒传/原文版水浒传/",
    },
    {
        "id": "sanguo",
        "title": "三国演义",
        "author": "罗贯中",
        "dynasty": "明",
        "file": "sanguo.txt",
        "repo": "https://github.com/hunterhug/china-literary",
        "train_chapters": ["第一回 宴桃园豪杰三结义 斩黄巾英雄首立功-原文.html"],
        "eval_chapters": ["第二回 张翼德怒鞭督邮 何国舅谋诛宦竖-原文.html"],
        "dir": "三国演义/原文版三国演义/",
    },
    {
        "id": "honglou",
        "title": "红楼梦",
        "author": "曹雪芹",
        "dynasty": "清",
        "file": "honglou.txt",
        "repo": "https://github.com/hunterhug/china-literary",
        "train_chapters": ["第一回 甄士隐梦幻识通灵 贾雨村风尘怀闺秀-原文.html"],
        "eval_chapters": ["第二回 贾夫人仙逝扬州城 冷子兴演说荣国府-原文.html"],
        "dir": "红楼梦/原文版红楼梦/",
    },
]

# 自写补充（原创，不入 v001 基线，留给后续小字号/标点/数字英文混排训练）
SELF_WRITTEN = """清晨的薄雾沿着河岸慢慢散开，远处的石桥、柳树和屋檐都露出清楚的轮廓。我沿着青石路向西走了三百多步，看见一位老人坐在门前整理旧书，书的封面上写着“山川笔记”四个字。
他说，读书不必贪多，每天认真读十页，把不懂的字记下来，三个月以后自然会有长进。我点点头，把这段话写在随身携带的笔记本上，又在旁边标了日期：2026年10月18日。
院子里的桂花开了，风一吹，细小的花瓣落在桌角。孩子们在树下数着花瓣，一个说有五片，另一个说只有四片；他们争了半晌，最后一起笑起来，跑去井边打水洗手。
下午的阳光从窗棂间照进来，在纸面上留下整齐的方格。母亲把晒干的豆子装进布袋，又在袋口系了一根红绳，叮嘱我出门时别忘了带伞，因为傍晚可能有一场短雨。
河面上驶过一条小木船，船头站着一位戴草帽的渔夫。他把网撒向水面，过了片刻又慢慢收回来，网里只有几尾小鱼和几片水草。他并不着急，把鱼放回河里，哼着歌向桥下划去。
夜里的风比白天凉，街边的灯一盏接一盏亮起来。卖馄饨的小店冒着白气，老板一边包馄饨一边同客人聊天，说今年的雨水正好，地里的麦子应该会有好收成。
我把今天遇见的事按时间顺序写下来：早上七点出门，八点到达旧书摊，十点在河边休息，下午三点回家，晚上整理笔记。写完以后又读了一遍，改掉了两个错别字，心里觉得踏实。
村口有一棵老槐树，树干很粗，三个孩子手拉手才能围住。听长辈说，这棵树已经活了二百多年，见过许多来往的行人，也听过许多有趣的故事。
春天的雨水细而密，落在瓦片上几乎没有声音。田野里的麦苗喝足了水，颜色一天比一天深；几只燕子从屋檐下飞过，停在电线上，像一串整整齐齐的音符。
先生教书时总爱提一个问题：“这句话里的‘之’字，究竟指代什么？”学生们低头翻书，有人说是河水，有人说是行人，先生笑着说：“先别急，把前后两句连起来读一遍，再想想看。”
集市上人来人往，卖菜的、卖布的、卖陶器的摊位排成两行。一个小孩举着糖葫芦从人群中穿过，不小心撞到了木桶，桶里的水晃出几滴，落在青石板上，很快就干了。
我借了一本《诗经》选读，第一页写着“关关雎鸠，在河之洲”。虽然有些字还不认识，但对照注释读下去，也能明白大意。读到喜欢的句子，就用铅笔轻轻画一道线。
秋天的傍晚，天边有一层淡淡的红色。我们沿着田埂走回家，路边堆着新割的稻草，空气里有一股清甜的味道。弟弟跑在前面，不时回头喊我快一点，声音传得很远。
雨停以后，屋檐还在滴水。我推开窗，看见院子里的水缸满了，浮着两片树叶；一只麻雀落在缸沿上，低头喝了一口水，又扑棱着翅膀飞走了。
老先生的书桌上摆着三样东西：一方砚台、一支毛笔、一本翻旧了的字典。他说，遇到不认识的字，先查偏旁，再数笔画，最后按读音去找，十有八九能找到；如果还找不到，就把它抄下来，问别人。
山脚下的小路弯弯曲曲，两旁长满了野花。我们走了半个小时，来到一座石亭前，亭柱上刻着一副对联，字迹有些模糊，但还能认出“清风”和“明月”四个字。
傍晚的云层很低，远处的山影一层叠着一层。我坐在窗前写日记，写到一半停下笔，听见邻居家的收音机正在播报天气：明天多云转晴，气温十八到二十五度，适合出行。
老师在黑板上写了八个字：“循序渐进，温故知新。”然后让我们每人用这两个词语各造一个句子。我写的是：学习要循序渐进，每天复习一点，才能温故知新。
集市东头有一家修表铺，门面不大，墙上挂着几十只旧钟表，滴答滴答响成一片。师傅戴着放大镜，用细小的镊子夹起一枚齿轮，动作又稳又轻，像在给钟表看病。
雪后的清晨，屋顶和树枝都白了。几个孩子在空地上堆雪人，用两颗黑豆做眼睛，用半根胡萝卜做鼻子；太阳出来以后，雪人慢慢变小，他们约好明天再来给它添一件新“衣服”。
村后的山坡上种着一片竹林，风过时沙沙作响。爷爷说，竹子前四年只长三厘米，第五年开始每天能长三十厘米；做人做事也是这样，先扎根，再向上。
我把这些句子分成三组：第一组写景，第二组叙事，第三组说理。每组各挑两句朗读，读准停顿和语气，再把不认识的字查一遍，记在生字本上。
"""
SELF_WRITTEN_PARAS = [p.strip() for p in SELF_WRITTEN.strip().splitlines() if p.strip()]


def fetch(url: str, local_dir: Path | None, rel_path: str) -> str:
    if local_dir and (local_dir / rel_path).exists():
        return (local_dir / rel_path).read_text(encoding="utf-8", errors="ignore")
    quoted = urllib.parse.quote(url, safe=":/%")
    req = urllib.request.Request(quoted, headers={"User-Agent": "shuangji-ocr-corpus/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="ignore")


def clean_html_paragraphs(raw: str) -> list[str]:
    body = raw[raw.find("<body"):] if "<body" in raw else raw
    out: list[str] = []
    for m in re.finditer(r"<p([^>]*)>(.*?)</p>", body, re.S):
        attrs, inner = m.group(1), m.group(2)
        if "class=" in attrs or "<a " in inner or "下一节" in inner or "首页" in inner:
            continue
        if "©" in inner or "版权所有" in inner or "copyright" in attrs:
            continue
        text = re.sub(r"<br\s*/?>", "\n", inner)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text)
        text = re.sub(r"[\ue000-\uf8ff]", "", text)
        text = re.sub(r"\s+", "", text).strip()
        if not text:
            continue
        if text in {"诗曰：", "诗曰:", "词曰：", "有诗为证：", "正是："}:
            continue
        if len(text) < 14:
            continue
        out.append(text)
    return out


def clean_daodejing(raw: str) -> tuple[list[str], list[str], int, int]:
    s = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    chapters: list[list[str]] = []
    cur: list[str] | None = None
    for line in s.splitlines():
        l = line.strip()
        if not l or l.startswith("```"):
            continue
        if l.startswith("<font") or l.startswith("##") or l.startswith("# "):
            plain = re.sub(r"\s+", "", l)
            if re.search(r"第[零一二三四五六七八九十百]+章", plain):
                cur = []
                chapters.append(cur)
            continue
        t = re.sub(r"[\ue000-\uf8ff]", "", l)
        t = re.sub(r"\s+", "", t).replace("﹔", "；").replace("﹖", "？")
        if t and cur is not None:
            cur.append(t)
    if len(chapters) != 81:
        raise RuntimeError(f"道德经解析章节数异常: {len(chapters)}")
    # 每章合并为一个段落（原文是分句式排版，按章为自然段更接近阅读页面）
    chapter_paras = ["".join(c) for c in chapters]
    train = chapter_paras[:40]
    eval_ = chapter_paras[40:]
    return train, eval_, len(train), len(eval_)


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline-dir", default="", help="本地已经克隆的 china-literary 目录（可选）")
    args = ap.parse_args()
    local_dir = Path(args.offline_dir) if args.offline_dir else None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    entries = []

    for item in NOVELS:
        train_paras: list[str] = []
        eval_paras: list[str] = []
        for chap in item["train_chapters"]:
            raw = fetch(RAW_CN + item["dir"] + chap, local_dir, item["dir"] + chap)
            train_paras.extend(clean_html_paragraphs(raw))
        for chap in item["eval_chapters"]:
            raw = fetch(RAW_CN + item["dir"] + chap, local_dir, item["dir"] + chap)
            eval_paras.extend(clean_html_paragraphs(raw))
        if len(train_paras) < 10 or len(eval_paras) < 10:
            raise RuntimeError(f"{item['title']} 清洗后段落不足: {len(train_paras)}/{len(eval_paras)}")
        paras = train_paras + eval_paras
        text = "\n\n".join(paras) + "\n"
        path = OUT_DIR / item["file"]
        path.write_text(text, encoding="utf-8")
        entries.append({
            "id": item["id"],
            "title": item["title"],
            "author": item["author"],
            "dynasty": item["dynasty"],
            "kind": "public-domain-classic",
            "license": "public-domain",
            "source_repo": item["repo"],
            "source_commit": COMMIT_CN,
            "source_urls": [RAW_CN + item["dir"] + c for c in item["train_chapters"] + item["eval_chapters"]],
            "file": item["file"],
            "sha256": sha256_text(text),
            "train_chapters": [c.replace("-原文.html", "").replace(".html", "") for c in item["train_chapters"]],
            "eval_chapters": [c.replace("-原文.html", "").replace(".html", "") for c in item["eval_chapters"]],
            "train_range": [0, len(train_paras)],
            "eval_range": [len(train_paras), len(paras)],
            "paragraphs_total": len(paras),
            "paragraphs_train": len(train_paras),
            "paragraphs_eval": len(eval_paras),
            "chars_total": sum(len(p) for p in paras),
            "chars_train": sum(len(p) for p in train_paras),
            "chars_eval": sum(len(p) for p in eval_paras),
            "use_in_v001": True,
        })

    # 道德经
    url_dd = RAW_DD + urllib.parse.quote("道德经.md")
    raw = fetch(url_dd, None, "道德经.md")
    dd_train, dd_eval, n_train_p, n_eval_p = clean_daodejing(raw)
    paras = dd_train + dd_eval
    text = "\n\n".join(paras) + "\n"
    path = OUT_DIR / "daodejing.txt"
    path.write_text(text, encoding="utf-8")
    entries.append({
        "id": "daodejing",
        "title": "道德经",
        "author": "老子",
        "dynasty": "春秋",
        "kind": "public-domain-classic",
        "license": "public-domain",
        "source_repo": "https://github.com/kwezdj123/DAODEJING",
        "source_commit": COMMIT_DD,
        "source_urls": [url_dd],
        "file": "daodejing.txt",
        "sha256": sha256_text(text),
        "train_chapters": ["第1章-第40章"],
        "eval_chapters": ["第41章-第81章"],
        "train_range": [0, n_train_p],
        "eval_range": [n_train_p, len(paras)],
        "paragraphs_total": len(paras),
        "paragraphs_train": n_train_p,
        "paragraphs_eval": n_eval_p,
        "chars_total": sum(len(p) for p in paras),
        "chars_train": sum(len(p) for p in dd_train),
        "chars_eval": sum(len(p) for p in dd_eval),
        "use_in_v001": True,
    })

    # 自写补充
    text = "\n\n".join(SELF_WRITTEN_PARAS) + "\n"
    (OUT_DIR / "zibian.txt").write_text(text, encoding="utf-8")
    half = len(SELF_WRITTEN_PARAS) // 2
    entries.append({
        "id": "zibian",
        "title": "自写补充句子",
        "author": "霜迹项目",
        "dynasty": "现代",
        "kind": "self-authored",
        "license": "project-original",
        "source_repo": "",
        "source_commit": "",
        "source_urls": [],
        "file": "zibian.txt",
        "sha256": sha256_text(text),
        "train_chapters": ["前半段落（备用）"],
        "eval_chapters": ["后半段落（备用）"],
        "train_range": [0, half],
        "eval_range": [half, len(SELF_WRITTEN_PARAS)],
        "paragraphs_total": len(SELF_WRITTEN_PARAS),
        "paragraphs_train": half,
        "paragraphs_eval": len(SELF_WRITTEN_PARAS) - half,
        "chars_total": sum(len(p) for p in SELF_WRITTEN_PARAS),
        "chars_train": sum(len(p) for p in SELF_WRITTEN_PARAS[:half]),
        "chars_eval": sum(len(p) for p in SELF_WRITTEN_PARAS[half:]),
        "use_in_v001": False,
    })

    manifest = {
        "schema": "shuangji-clean-doc-sources-v1",
        "created": "2027-01-02",
        "note": "仅收录公版古籍正文与项目原创补充；按回/章隔离 train/eval。",
        "v001_sources": [e["id"] for e in entries if e["use_in_v001"]],
        "entries": entries,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(entries)} sources -> {OUT_DIR}")
    for e in entries:
        print(f"  {e['title']}: {e['chars_total']} chars, paragraphs {e['paragraphs_train']} train / {e['paragraphs_eval']} eval")
    return 0


if __name__ == "__main__":
    sys.exit(main())
