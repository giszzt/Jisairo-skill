#!/usr/bin/env python3
"""段落与句间层检查：段首怎么起笔、相邻两段怎么接、段内句与句怎么咬合、小节末尾怎么收口。

scan.py 和 layers.py 调用这里的统计，和作者语料对照。单独运行时输出接缝表，供 SKILL.md 第 5 步的接缝审使用。

接缝分三层：
  1. 段间接缝：同一节里相邻两段的交界处，上一段的末句和下一段的首句。
  2. 段内句接：同一段内相邻两句的交界处，看后一句是否靠"尾首概念咬合"或"关系路标词"接住前一句。
  3. 小节收尾：每个小节（## / ###）的末尾，看是否停在裸公式、参数说明、未解读图表或未收拢的分条子项上。

用法：
    python scripts/seams.py <稿件.md> --genre paper|proposal|workplan|wechat|general [--out 接缝表.md]
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CJK = "一-鿿"

# 段首先报数：首句不长，含"三类""两条路线""四项任务"这类数目。作者段首要交代几项时，多在同一个长句里把各项说出来
COUNT = re.compile(r"[两二三四五六七八九十几]\s*(?:个|项|类|种|条|大|方面|方向|层|步|部分|阶段|环节|维度|方式|路线|原则|特征|问题|任务|要素|模式|层级|条件|组)")
PREVIEW_MAX = 45

# 段首交代这一段在整体里的位置：范围、举例、背景、转折、承上、并列的另一项、收束
POSITION = re.compile(
    r"^(?:（[\d一二三四五六七八九十]+）)?(?:"
    r"在[^，。]{2,30}(?:方面|中|上|领域|阶段|层面|过程中|基础上|背景下|之外)|对于|就[^，。]{1,15}而言|"
    r"以[^，。]{1,25}为例|如|例如|比如|"
    r"随着|当前|目前|近年来|"
    r"然而|但|尽管|虽然|与[^，。]{1,20}(?:相比|不同)|相较|相比|"
    r"而|前者|后者|上述|针对上述|为此|有鉴于此|基于此|因此|由此|"
    r"另一方面|一方面|此外|另外|同时|与此同时|除[^，。]{1,20}(?:外|之外)|"
    r"综上|总体|具体而言|具体来说|其中)"
)
POSITION_INNER = re.compile(r"另一|同样|也|还|则|又")

# 段内句首的关系路标、位置框定、阶段顺承、目的导引或近距回指（覆盖各语义功能族）
SENT_LINK_HEAD = re.compile(
    r"^(?:[（(][\d一二三四五六七八九十]+[）)]|\d+[\.、）)])?\s*(?:"
    r"其中|具体(?:而言|来说|来看|以|包括|表现为|体现为)|例如|如|比如|以[^，。]{1,28}为例|换言之|即|亦即|尤其是|特别是|"
    r"在此[^，。]{0,12}上|基于|依托|立足|依据|按照|按|根据|围绕|针对|面向|结合|综合|统筹|通过|利用|借助|采用|沿着|顺应|遵循|"
    r"有鉴于此|鉴于|为此|对此|因此|是以|由此|据此|至此|进而|从而|故|"
    r"随后|接着|继而|进一步|在此期间|与此同时|同时|此外|另外|相应地|同理|"
    r"进入|待|当|随着|截至|自|经过|完成|在[^，。]{1,30}(?:方面|层面|阶段|维度|尺度|环节|过程|条件|背景|基础|范围|模式|机制|体系|框架|中|上|下|内|外|前|后|时|间|初|末|期|底)|"
    r"为(?:了|实现|解决|弥补|打通|保障|确保|避免|防止|提升|提高|降低|减少|推动|促进|支撑|支持|满足|适应|应对|弄清|明晰|验证|检验|刻画|表征|识别|提取|构建|建立)|"
    r"然而|但|不过|尽管|虽然|而(?:在|对于|当|就|针对|面向)?|反之|相反|相比|相较|不同于|与[^，。]{1,22}(?:相比|不同|一致|相似|相近|对应)|除[^，。]{1,22}(?:外|之外)|"
    r"一方面|另一方面|首先|其次|再者|最后|一是|二是|三是|四是|其一|其二|其三|前者|后者|二者|两者|第一|第二|第三|"
    r"对于|关于|就[^，。]{1,18}(?:而言|来看|来说)|从[^，。]{1,22}(?:看|来看|而言|出发|角度|层面|维度)|"
    r"总体(?:而言|上|来看)|整体(?:而言|上|来看)|综上(?:所述)?|可见|不难看出|结果表明|分析表明|实验表明|实践表明|数据显示|"
    r"上述|前述|以上|该|此|这|其|各|每|任一)"
)
SENT_LINK_INNER = re.compile(
    r"^(?:[^，。]{1,22})(?:也|还|则|又|亦|同样|进一步|随后|接着|再|仍|均|都|已|分别|共同|依次|逐一|先后|同步)"
)
REP_CONN_RE = re.compile(r"^(其中|具体而言|具体来说|在此基础上|基于此|同时|与此同时|此外|另外|为此|因此|是以|然而)[，,、]")

# 句内分句衔接：识别单主干推进动词/介词/连词 vs 平行新主语硬切（多主语逗号粘连）
CHAIN_START = re.compile(
    r"^(?:并|且|而且|并且|进而|从而|以|以便|以期|为|为了|实现|构建|建立|形成|支撑|支持|提供|促进|推动|提升|提高|降低|减少|避免|确保|保障|满足|适应|服务|辅助|助力|"
    r"研究|开展|完善|加强|发挥|发展|加快|不断|充分|有效|全面|深入|系统|逐步|持续|重点|着力|积极|探索|提出|研发|设计|优化|改善|解决|突破|赋能|带动|引领|强化|深化|拓展|丰富|健全|落实|"
    r"同时|此外|另外|其中|以及|或者|或|使|使得|将|对|对于|从|向|往|由|在|当|若|如|如果|则|即|亦即|尤其是|特别是|主要|进一步|随后|接着|再|先|后|"
    r"基于|结合|依托|通过|利用|借助|采用|依据|按照|根据|围绕|针对|面向|立足|耦合|融合|综合|统筹|协同|随着|尽管|虽然|"
    r"但|然而|不过|却|而|不仅|既|也|还|又|均|都|已|可|能|需|应|拟|待|其|该|此|这|上述|前述|难以|无法|尚未|缺乏|存在|成为|作为|属于|具有|具备)"
)
SUBJECT_PRED = re.compile(
    r"^([一-鿿A-Za-z0-9“”\"（）()]{2,14})(?:是|为|则|主要|侧重|聚焦|包括|分为|下设|涵盖|包含|采用|由|负责|用于|关系到|取决于|依赖|决定|影响|承担|处于|位于|代表|反映|体现|将|需|应|可)"
)


def normalize(text: str) -> str:
    text = text.replace("\r", "")
    # PDF 抽取的语料在汉字和标点之间留了空格
    return re.sub(rf"(?<=[{CJK}，。、；：（）“”])[ \t　]+(?=[{CJK}，。、；：（）“”])", "", text)


def blocks(text: str, genre: str = "paper") -> list[tuple[int, str] | None]:
    """逐行切段。返回 (行号, 段落)，None 表示相邻关系在这里断开。公众号一句一段，门槛放低。"""
    min_cjk = 6 if genre == "wechat" else 30
    text = re.sub(r"\A---\n.*?\n---\n", "", normalize(text), flags=re.S)
    out: list[tuple[int, str] | None] = []
    in_code = False
    for i, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            out.append(None)
            continue
        if not line:
            continue  # 空行只是段落分隔，不打断相邻关系
        if in_code or line.startswith(("#", "|", ">", "!", "- ", "* ", "$", "[")):
            out.append(None)
            continue
        if re.match(r"^(?:图|表)\s*\d", line) or re.match(r"^\*\*[^*]{1,24}\*\*\s*$", line):
            out.append(None)
            continue
        cjk = len(re.findall(rf"[{CJK}]", line))
        if cjk < min_cjk:  # 正式文体的短行多是小标题、条目标签、图注，不当作正文段落
            out.append(None)
            continue
        out.append((i, line))
    return out


def split_sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in re.findall(r"[^。！？]+[。！？]?", paragraph) if len(re.findall(rf"[{CJK}]", s)) >= 4]


def is_item(paragraph: str) -> bool:
    return bool(re.match(
        r"^(?:（[\d一二三四五六七八九十]+）|\(\d+\)|\d+[\.、．)]|[一二三四五六七八九十]+、|第[一二三四五六七八九十]+[，、是：:]|"
        r"\*\*[一-鿿A-Za-z0-9]{2,12}[：:]\*\*|\*\*[一-鿿A-Za-z0-9]{2,12}\*\*[：:])",
        paragraph,
    ))


FIELD_HEAD_RE = re.compile(r"^([一-鿿A-Za-z0-9]{2,10})[：:]")
RHETORIC_HEADS = {"核心问题", "关键问题", "核心判断", "基本判断", "核心结论", "结论很明确", "答案很明确", "一句话总结"}


def bigrams(text: str) -> set[str]:
    text = re.sub(rf"[^{CJK}]", "", text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def preview_opening(first: str) -> bool:
    m = COUNT.search(first)
    if not m or len(re.sub(r"\s", "", first)) > PREVIEW_MAX or "：" in first:
        return False
    # "上述三条路线""这两类任务"是指回前文，不是先报数
    return not re.search(r"(?:上述|前述|以上|这|该|此|前面|前文)[^，。]{0,3}$", first[:m.start()])


def positioned(first: str) -> bool:
    return bool(POSITION.search(first)) or bool(POSITION_INNER.search(first[:15]))


def is_cold_sent_pair(a: str, b: str) -> bool:
    """判断同一段内相邻两句是否既无语义功能过渡，又无概念咬合（尾首顶真）。"""
    b_clean = b.strip()
    if SENT_LINK_HEAD.search(b_clean) or SENT_LINK_INNER.search(b_clean):
        return False
    bg_a = bigrams(a)
    bg_b_head = bigrams(b_clean[:30])
    bg_b_all = bigrams(b_clean)
    sh_head = len(bg_a & bg_b_head) / max(1, len(bg_b_head))
    sh_all = len(bg_a & bg_b_all) / max(1, len(bg_b_all))
    if sh_head >= 0.08 or sh_all >= 0.10:
        return False
    a_tail = re.sub(rf"[^{CJK}]", "", a)[-35:]
    b_open = re.sub(rf"[^{CJK}]", "", b_clean)[:12]
    b_open_bg = {b_open[i:i + 2] for i in range(len(b_open) - 1)}
    a_tail_bg = {a_tail[i:i + 2] for i in range(len(a_tail) - 1)}
    return not bool(b_open_bg & a_tail_bg)


def find_overused_connectors(paras: list[dict]) -> list[tuple[str, int, float]]:
    """检测句首是否反复套用同一两个固定过渡词（如段段都写'其中，''在此基础上，'）。"""
    sents = [s for p in paras if not p["item"] for s in split_sentences(p.get("body", ""))]
    n = len(sents)
    if n < 15:
        return []
    cnt: Counter[str] = Counter()
    for s in sents:
        m = REP_CONN_RE.match(s.strip())
        if m:
            cnt[m.group(1)] += 1
    over = []
    for w, c in cnt.most_common():
        rate = c / n
        limit_rate = 0.055 if w in ("因此", "同时") else 0.046
        min_c = 5 if w in ("因此", "同时") else 4
        if c >= min_c and rate > limit_rate:
            over.append((w, c, rate))
    return over


def is_comma_splice(sent: str) -> bool:
    """判断长句是否把多个主语不同的平行独立分句用逗号硬拼在一起（多主语逗号粘连）。"""
    s = re.sub(r"（[^）]*）|\([^)]*\)", "", sent.strip())
    if len(re.findall(rf"[{CJK}]", s)) < 80 or "；" in s or "：" in s:
        return False
    clauses = [c.strip() for c in s.split("，") if len(re.findall(rf"[{CJK}]", c)) >= 6]
    if len(clauses) < 4:
        return False
    indep_switches = 0
    for c in clauses[1:]:
        if CHAIN_START.search(c):
            continue
        if SUBJECT_PRED.search(c):
            indep_switches += 1
    return indep_switches >= 2


def check_section_endings(text: str, genre: str = "paper") -> list[dict]:
    """检查正式文体每个小节（## / ###）的末尾是否悬空停在裸公式、参数说明或未解读图表上。"""
    if genre == "wechat":
        return []
    text = re.sub(r"\A---\n.*?\n---\n", "", normalize(text), flags=re.S)
    sections: list[tuple[int, str, list[tuple[int, str]]]] = []
    curr_head: tuple[int, str] | None = None
    curr_body: list[tuple[int, str]] = []
    in_code = False

    for i, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not line:
            continue
        if re.match(r"^#{2,4}\s+\S", line):
            if curr_head and curr_body:
                sections.append((curr_head[0], curr_head[1], curr_body))
            curr_head = (i, re.sub(r"^#+\s*", "", line).strip())
            curr_body = []
        elif curr_head is not None:
            curr_body.append((i, line))
    if curr_head and curr_body:
        sections.append((curr_head[0], curr_head[1], curr_body))

    dangling: list[dict] = []
    for h_line, h_txt, body in sections:
        if any(k in h_txt for k in ("参考文献", "考核指标", "预期成果", "进度", "经费")):
            continue
        last_line_no, last_line = body[-1]
        prose_lines = [(ln, b) for ln, b in body if not b.startswith(("|", "$$", "!", ">")) and not re.match(r"^(?:图|表)\s*[\d.\-]", b)]
        if not prose_lines:
            continue
        last_prose_no, last_prose = prose_lines[-1]
        reasons = []
        if last_line.startswith("$$") or (re.search(r"[（(]\d+[-—.]\d+[）)]$", last_line) and len(re.findall(rf"[{CJK}]", last_line)) < 25):
            reasons.append("裸公式收尾")
        elif re.match(r"^(?:式中|其中)[，,：:]", last_prose):
            tail_sent = split_sentences(last_prose)[-1] if split_sentences(last_prose) else last_prose
            if not re.search(r"从而|进而|实现|支撑|提供|用于|表明|反映|构成|形成|由此|因此|作为", tail_sent):
                reasons.append("公式参数说明直接收尾")
        elif (last_line.startswith("|") or re.match(r"^(?:图|表)\s*[\d.\-]", last_line)) and re.search(r"(?:如下图|见下表|如图\s*[\d.\-]|见表\s*[\d.\-])[^。！？]{0,8}[。！？]?$", last_prose):
            reasons.append("图表指代后无解读或收束直接结束小节")
        if reasons:
            tail_preview = split_sentences(last_prose)[-1] if split_sentences(last_prose) else last_prose
            dangling.append({
                "head_line": h_line,
                "line": last_line_no,
                "heading": h_txt,
                "last": tail_preview[-65:],
                "reason": "、".join(reasons),
            })
    return dangling


def analyse(text: str, genre: str = "paper") -> dict:
    """段落、段内句接、逗号粘连和小节收尾的逐项结果。"""
    formal = genre != "wechat"
    raw_blocks = blocks(text, genre)
    # 统计全文行首无加粗字段标签（如"责任部门：""具体流程："）的出现次数，重复出现或连续并列时按结构化条目对待
    field_counts: Counter[str] = Counter()
    block_fields: dict[int, str] = {}
    for idx, b in enumerate(raw_blocks):
        if b is None:
            continue
        m = FIELD_HEAD_RE.match(b[1])
        if m and m.group(1) not in RHETORIC_HEADS:
            field_counts[m.group(1)] += 1
            block_fields[idx] = m.group(1)

    paras, seams_list = [], []
    sent_pairs, cold_sents, splices = [], [], []
    prev = None
    for idx, b in enumerate(raw_blocks):
        if b is None:
            prev = None
            continue
        line_no, para = b
        sents = split_sentences(para)
        if not sents:
            prev = None
            continue
        first, last = sents[0], sents[-1]
        is_schema_field = idx in block_fields and (
            field_counts[block_fields[idx]] >= 2 or (idx - 1 in block_fields) or (idx + 1 in block_fields)
        )
        item_flag = is_item(para) or is_schema_field
        para_splices = [s for s in sents if formal and not item_flag and is_comma_splice(s)]
        for sp in para_splices:
            splices.append({"line": line_no, "sent": sp})

        para_cold_sents = []
        if formal and not item_flag and len(sents) >= 2:
            for a, nxt_s in zip(sents, sents[1:]):
                cold_flag = is_cold_sent_pair(a, nxt_s)
                pair_info = {"line": line_no, "prev": a, "next": nxt_s, "cold": cold_flag}
                sent_pairs.append(pair_info)
                if cold_flag:
                    para_cold_sents.append(pair_info)
                    cold_sents.append(pair_info)

        info = {
            "line": line_no,
            "first": first,
            "last": last,
            "item": item_flag,
            "preview": formal and len(sents) >= 2 and not item_flag and preview_opening(first),
            "single": len(sents) == 1,
            "nsent": len(sents),
            "positioned": positioned(first),
            "cold_sents": len(para_cold_sents),
            "splices": len(para_splices),
        }
        paras.append(info)
        if prev is not None:
            head = bigrams(first[:20])
            shared = len(head & bigrams(prev["first"] + prev["last"] + prev.get("body", ""))) / max(1, len(head))
            recap = len(bigrams(first) & bigrams(prev["last"])) / max(1, len(bigrams(first)))
            seams_list.append({"prev": prev, "next": info, "shared": shared, "recap": recap, "formal": formal})
        info["body"] = para
        prev = info
    dangling_sections = check_section_endings(text, genre) if formal else []
    overused_conns = find_overused_connectors(paras) if formal else []
    return {
        "paras": paras,
        "seams": seams_list,
        "sent_pairs": sent_pairs,
        "cold_sents": cold_sents,
        "splices": splices,
        "dangling_sections": dangling_sections,
        "overused_conns": overused_conns,
    }


def rates(result: dict) -> dict:
    """段落层与句接层的几项比例，scan.py 和 layers.py 拿它和作者语料逐篇对照。"""
    prose = [p for p in result["paras"] if not p["item"]]
    n = len(prose)
    if not n:
        return {"n": 0}
    seams_list = result["seams"]
    multi = [p for p in prose if not p["single"]]
    sent_pairs = result.get("sent_pairs", [])
    cold_sents = result.get("cold_sents", [])
    total_sents = sum(p["nsent"] for p in prose)
    splices = result.get("splices", [])
    return {
        "n": n,
        "preview": sum(p["preview"] for p in prose) / n,
        "positioned": sum(p["positioned"] for p in prose) / n,
        # 段首句只看两句以上的段落，单句段的首句就是整段
        "first_len": statistics.median(len(re.sub(r"\s", "", p["first"])) for p in (multi or prose)),
        "single": sum(p["single"] for p in prose) / n,
        "multi3": sum(p["nsent"] >= 3 for p in prose) / n,
        "seams": len(seams_list),
        "cold": (sum(1 for s in seams_list if "可能断开" in flags(s)) / len(seams_list)) if seams_list else 0.0,
        "sent_pairs": len(sent_pairs),
        "cold_sent_n": len(cold_sents),
        "cold_sent": (len(cold_sents) / len(sent_pairs)) if sent_pairs else 0.0,
        "splice_n": len(splices),
        "splice": (len(splices) / total_sents) if total_sents else 0.0,
    }


def flags(seam: dict) -> list[str]:
    nxt = seam["next"]
    out = []
    if nxt["preview"]:
        out.append("先报数")
    if seam["recap"] >= 0.4:
        out.append("复述上段")
    if seam["formal"] and not nxt["positioned"] and seam["shared"] < 0.1 and not nxt["item"]:
        out.append("可能断开")
    return out


def clip(s: str, n: int) -> str:
    s = s.replace("|", "｜")
    return s if len(s) <= n else s[:n] + "…"


def seam_table(text: str, genre: str = "paper") -> str:
    result = analyse(text, genre)
    seams_list = result["seams"]
    out = ["# 接缝表", "",
           "逐对读，看下一段的首句是不是从上一段接下来的。作者的段首一般会交代这一段和前文的关系，"
           "比如范围（在……方面）、举例（以……为例）、背景（当前、随着）、转折（然而、尽管）、承上（上述、前者、而……则）、"
           "并列的另一项（另一方面、同样），或者从上一段刚出现的对象起笔。"
           "段首交代几项内容时，作者在同一句里把各项名字说出来，不先用一句短句报数。",
           "",
           "标了提示的接缝逐个看，没标的也要读。改的是段首句，让它说出这一段和前文的关系，关系要和内容对得上，"
           "不要在每段前面补同一个连接词，也不要把上一段的结论再说一遍。",
           ""]
    if not seams_list:
        out += ["没有相邻的正文段落。", ""]
    else:
        out += ["| # | 行 | 上一段末句 | 下一段首句 | 提示 |", "|---:|---:|---|---|---|"]
        for i, s in enumerate(seams_list, start=1):
            out.append(f"| {i} | {s['next']['line']} | {clip(s['prev']['last'], 60)} | {clip(s['next']['first'], 80)} | {'、'.join(flags(s))} |")
        r = rates(result)
        out += ["", f"共 {r['seams']} 对段间接缝，标"
                f"\"先报数\" {sum('先报数' in flags(s) for s in seams_list)} 对，"
                f"\"复述上段\" {sum('复述上段' in flags(s) for s in seams_list)} 对，"
                f"\"可能断开\" {sum('可能断开' in flags(s) for s in seams_list)} 对。", "",
                "\"先报数\"作者几乎不写，要改。\"可能断开\"只说明首句既没交代和前文的关系，也没用到上一段的词，"
                "作者原文里也有不少这样接的，读一遍觉得顺就留。", ""]

    if genre != "wechat":
        overused = result.get("overused_conns", [])
        if overused:
            out += ["## 句首过渡词扎堆", "",
                    "下面这些句首过渡词在本稿中高频重复出现，属于把示例词当成了固定句首模板。"
                    "请将大部分改为直接从上一句末尾落下的概念、子项名称、动作目的或工序阶段起笔（无需加连接词），其余换用同功能族的其他自然表达：", ""]
            for w, c, r_val in overused:
                out.append(f"- **\"{w}，\"** 作为句首出现 {c} 次（占全文句子 {r_val:.1%}）")
            out.append("")

        cold_sents = result.get("cold_sents", [])
        sent_pairs = result.get("sent_pairs", [])
        out += ["## 段内句间衔接", "",
                f"共 {len(sent_pairs)} 对段内相邻句，其中 {len(cold_sents)} 对（{len(cold_sents)/max(1,len(sent_pairs)):.0%}）"
                "在字面上既未复现上一句的词汇，也未带明显的过渡结构。",
                "作者原文也有不少靠领域语义或工序自然承接的句子，通读觉得顺畅即保留。确属两句硬摆在一起的，"
                "优先让后一句直接接住前一句末尾落下的概念、子项名称、动作目的或阶段条件起笔（无需外挂连接词）；"
                "跨度较大时再按拆解、顺承、因果、并列、对比等关系选用贴切的自然表达，切忌为了消提示在各段反复塞入同几个固定连接词。", ""]
        if cold_sents:
            out += ["| # | 行 | 上一句末尾 | 下一句开头 |", "|---:|---:|---|---|"]
            for i, cs in enumerate(cold_sents[:30], start=1):
                prev_tail = cs["prev"] if len(cs["prev"]) <= 50 else "…" + cs["prev"][-50:]
                out.append(f"| {i} | {cs['line']} | {clip(prev_tail, 55)} | {clip(cs['next'], 65)} |")
            if len(cold_sents) > 30:
                out.append(f"\n……另有 {len(cold_sents) - 30} 对段内冷跳句。")
            out.append("")
        else:
            out += ["没有发现明显的段内句间冷跳。", ""]

        splices = result.get("splices", [])
        if splices:
            out += ["## 多主语逗号粘连长句", "",
                    f"发现 {len(splices)} 句可能把多个主语不同的独立分句用逗号硬拼成了一句。"
                    "作者的长句靠单一主干推理链（如\"针对……，基于……，结合……，构建……，实现……\"或一条完整因果链）成句；"
                    "当主语已切换为并列的另一组成部分（如依次介绍多类数据、多个模块、不同层次）时，在换主语处改用句号断开（或总分列举用分号）。", ""]
            for sp in splices[:15]:
                out.append(f"- 第 {sp['line']} 行：{clip(sp['sent'], 105)}")
            out.append("")

        dangling = result.get("dangling_sections", [])
        if dangling:
            out += ["## 小节收尾检查", "",
                    f"发现 {len(dangling)} 个小节末尾停在裸公式、参数说明或未解读的图表指代上。"
                    "检查是否需要补一句回到当前小节高度的收束，说明该公式/图表/子项得出了什么判断，或产出的结果如何交给下一环。", ""]
            for d in dangling:
                out.append(f"- 第 {d['line']} 行（{d['heading']}）[{d['reason']}]：…{d['last']}")
            out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="输出稿件的接缝表")
    parser.add_argument("draft", type=Path)
    parser.add_argument("--genre", required=True, choices=["paper", "proposal", "workplan", "wechat", "general"])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = seam_table(args.draft.read_text(encoding="utf-8"), args.genre)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
