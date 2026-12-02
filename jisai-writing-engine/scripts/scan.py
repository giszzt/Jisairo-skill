#!/usr/bin/env python3
"""交付前的机械扫描，对照 anti-patterns.md 和双模式基线（个人语料优先，冷启动自动回退内置默认数值基线）。

报告按层级从上往下排，先宏观后微观：
  结构剖面：已建档正式文体从全文到句子逐层对照基线，见 layers.py；接缝逐对看用 seams.py。
  标题检查：正式文体的各级标题，对照个人标题库 maintenance/headings/ 或默认标题基线。
  超标项：限量写法的密度超出正常范围，必须压下来，逐处列出位置。
  语域对照：正式文体常用与几乎不用的虚词和句式，两个方向都查。
  禁用句式：AI 默认会写、正式语域基本不写的句式，逐处列出，逐条判断。
  结构检查：标题紧邻、段首短句、超短句连发等。

用法：
    python scripts/scan.py <稿件.md> --genre paper|proposal|general [--out 报告.md]
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layers  # noqa: E402
import rules_hints  # noqa: E402
import seams  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINES_PATH = Path(__file__).resolve().parent / "default_baselines.json"

GENRE_LABELS = {
    "paper": "论文",
    "proposal": "课题",
    "general": "未建档正式文稿",
}
INDEXED_FORMAL = {"paper", "proposal"}
FORMAL = INDEXED_FORMAL | {"general"}

FIELD_LABEL_HEAD = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:[（(][\d一二三四五六七八九十]+[）)]|\d+(?:\.\d+)*[\.、）)]|[一二三四五六七八九十]+[、．.])?\s*"
    r"\*{0,2}([一-鿿A-Za-z0-9]{1,12})\*{0,2}\s*$"
)
META_LABELS = {
    "注", "说明", "备注", "式中", "其中", "示例", "例", "来源", "数据来源",
    "输入", "输出", "参数", "返回", "适用范围", "编制单位", "项目名称", "课题编号", "版本",
}
PROSE_RHETORIC_LABELS = {
    "核心问题", "关键问题", "核心判断", "基本判断", "核心结论",
    "结论很明确", "答案很明确", "一句话总结", "简言之", "换言之", "本质问题",
}

NEGATION_CONTRAST = (
    r"不再[^。；！？]{0,25}而是|不是[^。；！？]{0,30}而是|并非[^。；！？]{0,30}(?:而是|真正)|"
    r"而不(?:是|再|取决于|在于)|而非|不在于[^。；！？]{0,30}而在于|与其说[^。；！？]{0,25}不如说"
)

# 限量项：(名称, 正则, 至少几次才判超标, 是否逐处列出)
LIMITED = [
    ("冒号", r"[：:]", 3, False),
    ("破折号", r"——|—", 3, False),
    ("分号", r"[；;]", 4, False),
    ("括号", r"[（(]", 6, False),
    ("感叹号", r"[！!]", 2, False),
    ("这一", r"这一", 3, True),
    ("这/这些/这种等", r"这(?!一)", 4, True),
    ("它", r"它", 3, True),
    ("其", r"其(?=[一-鿿])(?![一二三四])", 5, True),
    ("一是/二是", r"(?:^|[，。；：、\s（(])[一二三四五六]是(?![否非])", 3, True),
    ("其一/其二", r"其[一二三四](?=[是，、])", 2, True),
    ("首先/其次/再者", r"首先|其次|再者", 2, True),
    ("一方面/另一方面", r"一方面", 3, True),
    ("强调词（真正/本质上等）", r"真正|本质上|实质上|从这个意义上说|说到底|归根结底", 3, True),
    ("正在/逐渐/日益", r"正在|逐渐|逐步|日益", 3, True),
    ("综上/总体而言", r"综上|总体而言", 2, True),
    ("这使得/从而/进而", r"这(?:也)?使得|从而|进而", 3, True),
    ("否定对比", NEGATION_CONTRAST, 2, False),
]

# 禁用句式：(名称, 正则, 适用文体, 判断提示)
BANNED = [
    ("否定对比（不是 A 而是 B 及其变体）", NEGATION_CONTRAST, None, "删掉否定的一半意思还完整，就只说肯定的那一半；读者确实持有被否定的认知时才保留"),
    ("元评论壳子", r"这意味着|值得注意的是|需要指出的是|重要的是|不难看出|通过对[^。]{0,20}的分析", None, "去掉壳子，直接说内容"),
    ("宣传式拔高", r"彰显|里程碑|划时代|新纪元|令人振奋", None, "后面没有具体机制就删，或落实成提供了什么、适用于哪里"),
    ("意义判断", r"具有(?:重要|重大|深远)的?(?:理论|现实|实践|战略)?意义|深刻(?:改变|影响|重塑)|标志着", None, "每处须带具体对象，如\"对实现……具有重要意义\"，光秃秃的意义判断按宣传式拔高处理"),
    ("借权威与无主来源", r"有研究表明|业界普遍认为|普遍认为|专家(?:指出|认为)|众所周知|显然|不言而喻", None, "写出出处，或改成有依据的正面判断"),
    ("宣传语与情感词", r"令人振奋|极其|非常重要|至关重要|梦想", FORMAL, "正式文体不用，换成具体内容"),
    ("套话收尾", r"拭目以待|未来可期|任重道远|前景广阔|值得期待", None, "删掉"),
    ("万能修饰词", r"结构性|系统性|战略性|全局性", None, "去掉后意思没损失就删；课题材料里对应具体指标时可留"),
    ("程度虚词", r"深入(?:分析|研究|探讨|剖析)|全面(?:分析|提升|推进)|系统地", None, "落实成具体维度"),
    ("空洞大词", r"认知重构|底层逻辑|范式颠覆|决策链路", None, "追问\"具体指什么\"，答不出就换"),
    ("目录式预告", r"以下(?:先|依次|分别|从|将)|下面将|接下来(?:将|，)|本(?:节|章|文)将(?:从|围绕|依次|分别)|从以下几个方面", None, "只报目录、删掉不损失信息的就删；带具体内容的预告可以留"),
    ("空泛时代背景开头", r"(?:^|[。！？]\s*)(?:随着[^，。]{0,20}发展|在[^，。]{0,15}时代背景下)", None, "有真实趋势就写出是什么，没有就删"),
    ("限定词堆叠", r"也许可能|或许可能|可能或许|在一定程度上[^。]{0,6}(?:可能|或许)", None, "同一层不确定性只留一个限定词"),
    ("层叠的\"的\"", r"(?:[^，。；：、的\s]{1,8}的){4,}", None, "调整语序，把长定语拆出来"),
    ("章节位置自指", r"本章|本节|上一章|下一章|上一节|下一节|第\s*[一二三四五六七八九十\d]+\s*章|\d+\.\d+\s*节|前文|(?<!上)下文", FORMAL, "过渡指向内容本身，不报目录"),
]

# 语域标记：(名称, 正则, 偏多时的提示, 偏少时的提示)。两个方向都查。
REGISTER = [
    ("把", r"把", "正式文体几乎不用把字句，改成\"将……\"或让动作对象直接作主语", None),
    ("被", r"被", "改成主动句或不带\"被\"的陈述", None),
    ("可以/能够/可", r"能够|可以|可(?=[一-鿿])", "直接陈述能力或结果（实现了、具备、支持），不要处处加\"可以\"", None),
    ("的", r"的", "定语链太长，名词直接复合（如\"多源数据融合方法\"），或拆出长定语", None),
    ("等（列举收尾）", r"等(?![待级同于])", None, "列举常写全几项再以\"等\"收尾"),
    ("基于", r"基于", None, "缺了交代数据、理论或工作依托的句式（可用\"基于/依托/立足/依据\"等同类表达，见文体卡\"语域\"，勿在每段机械堆同一词）"),
    ("构建", r"构建", None, "缺了建设类动词（可用\"构建/建立/搭建/形成\"等同类实义动词，见文体卡\"语域\"）"),
    ("支撑", r"支撑", None, "交代工作服务对象与作用落点的表述偏少（可用\"支撑/支持/服务/保障\"等同类表达，见文体卡\"语域\"）"),
    ("通过", r"通过", None, "缺了交代技术路径或实现手段的句式（可用\"通过/结合/采用/利用\"等同类表达）"),
    ("面向", r"面向", None, "缺了交代业务对象或场景需求的起笔（可用\"面向/针对/围绕/聚焦\"等同类表达）"),
    ("为…提供", r"为[^。]{1,20}提供", None, "缺了交代成果去向的出口表述（可用\"为……提供支撑/依据/参考\"或\"供……调用\"等同类表达）"),
    ("实现", r"实现", None, "缺了陈述达成效果的结果动词（可用\"实现/完成/达成/形成\"等同类表达）"),
    ("只是/却/不过", r"只是|不过|却", "说理散文腔，正式文体里几乎不用", None),
    ("本身/任何/不再", r"本身|任何|不再", "说理散文腔，正式文体里几乎不用", None),
    ("就", r"就", "口语副词，正式文体改成书面表达或删掉", None),
    ("问句", r"[？?]|什么|谁|哪些|哪个|怎么", "正式文体不用设问、反问和\"什么/谁/哪些\"式提问，改成陈述", None),
    ("即", r"即(?=[一-鿿])", "\"即\"用得太多，改成直接陈述", None),
    ("该/此", r"该|此(?=[一-鿿])", "不要用\"该\"\"此\"机械替换\"这一\"，重组句子或重复核心名词", None),
]

HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s")
SLOGAN_END = re.compile(r"不再|而是|而非|而不|越来越|越拉越|将越|才是|转向")

HEADING_NUM = re.compile(r"^\s*(?:\d+(?:\s*[\.．]\s*\d+)*[\.．、]?\s*|（[一二三四五六七八九十\d]+）|[一二三四五六七八九十]+、)")
HEADING_LEAD = r"(?:基于|面向|针对|融合|跨|服务|支撑|驱动|以|对|在|构建|建立|完善|加强|推进|加大|形成|打造|强化|开展|提升|实现|攻克|加快|部署|推动|促进|健全|落实|是)"
HEADING_FEATURE = r"(?:”|协同|融合|嵌入|驱动|导向|引领|主导|分辨率|精度|贯通|连通|共享|一体|下|中)$"
HEADING_ASPECT = (r"(?:需求|演进|演化|内涵|特征|作用|关系|组成|组织|逻辑|机理|诉求|理性|属性|要素|边界|适配|指导|检验|认知|"
                  r"形式化|谱系|范式|本质|意涵|张力|应用|分类|来源|路径|基础|手段|提出|必要性|框架|定位|构成|实现)$")
HEADING_THEORY = r"(?:机理|理性|逻辑|谱系|范式|本体认知|形式化|内涵|演进|诉求|张力|意涵|本质)$"
HEADING_SUMMARY = r"(?:要点|小结|总结|评述)$"


def load_default_baselines() -> dict:
    if not DEFAULT_BASELINES_PATH.exists():
        return {}
    return json.loads(DEFAULT_BASELINES_PATH.read_text(encoding="utf-8"))


def clean_heading(text: str) -> str:
    text = re.sub(r"^\s*#{1,6}\s*", "", text)
    return re.sub(r"\s+", "", HEADING_NUM.sub("", text)).strip("。")


def possessive_de(title: str) -> list[str]:
    """标题里非修饰性的"的"，返回"的"前面的话题词"""
    if re.match(HEADING_LEAD, title):
        return []
    topics = []
    for m in re.finditer("的", title):
        if title[max(0, m.start() - 1):m.end()] == "目的":
            continue
        seg = re.split(r"[：:、，]", title[:m.start()])[-1].split("的")[-1]
        if not seg or re.match(HEADING_LEAD, seg) or re.search(HEADING_FEATURE, seg):
            continue
        topics.append(seg)
    return topics


def draft_headings(draft: str) -> list[tuple[int, int, str]]:
    out, in_code = [], False
    for i, line in enumerate(draft.splitlines()):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        m = re.match(r"^\s{0,3}(#{1,6})\s+(.+)", line)
        if m and not in_code:
            out.append((i + 1, len(m.group(1)), clean_heading(m.group(2))))
    return out


def author_headings() -> list[str]:
    hdir = SKILL_ROOT / "maintenance" / "headings"
    if not hdir.exists():
        return []
    titles = []
    for f in sorted(hdir.glob("*.md")):
        if f.name.upper() == "README.MD":
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#") and not (f.name == "corpus-extract.md" and line.startswith("PDF")):
                titles.append(clean_heading(line))
    return [t for t in titles if t]


def heading_baseline_rates() -> tuple[float, float, str]:
    """返回 (a_de, a_yu, source_label)，个人标题库优先，否则回退内置默认基线。"""
    author = author_headings()
    if author:
        a_de = sum(1 for t in author if possessive_de(t)) / len(author)
        a_yu = sum(1 for t in author if re.search("[与和及]", t)) / len(author)
        return a_de, a_yu, f"对照个人标题库 {len(author)} 个"
    hb = load_default_baselines().get("headings", {})
    return float(hb.get("a_de", 0.02)), float(hb.get("a_yu", 0.12)), "对照内置默认标题基线"


def heading_check(draft: str) -> list[str]:
    heads = draft_headings(draft)
    if sum(1 for h in heads if h[1] == 1) == 1 and heads[0][1] == 1:
        heads = heads[1:]
    if not heads:
        return ["稿子里没有 Markdown 标题，跳过。", ""]
    a_de, a_yu, src_label = heading_baseline_rates()

    topic, other_de, restate, theory, slogan, yu = [], [], [], [], [], []
    parents: dict[int, str] = {}
    for n, level, title in heads:
        loc = f"- 第 {n} 行：{title}"
        topics = possessive_de(title)
        if topics and re.search(HEADING_ASPECT, title):
            topic.append(loc)
        elif topics:
            other_de.append(loc)
        upper = [parents[k] for k in sorted(parents) if k < level]
        if topics and upper and any(len(t) >= 2 and t in upper[-1] for t in topics):
            restate.append(f"- 第 {n} 行：{upper[-1]} → {title}")
        if re.search(HEADING_THEORY, title):
            theory.append(loc)
        if (title == "问题的提出" or "作为" in title or title.startswith("与")
                or (title.startswith("从") and "到" in title and not re.search("[“\"]", title))):
            slogan.append(loc)
        if re.search("[与和及]", title):
            yu.append(loc)
        parents = {k: v for k, v in parents.items() if k < level}
        parents[level] = title
    repeats = sorted(t for t in {h[2] for h in heads}
                     if re.search(HEADING_SUMMARY, t) and sum(1 for h in heads if h[2] == t) >= 3)

    out = [
        f"本稿标题 {len(heads)} 个，{src_label}。改法见下文提示与 anti-patterns.md，只删掉\"的\"不算改好。"
        "直接取自任务书考核指标原名、合同交付物、法规标准、固定模板目录或需与正文表格逐字对齐的专名标题，原样保留不改。",
        "",
    ]
    found = False

    STANDARD_YU = {
        "结论与讨论", "结论与建议", "讨论与结论", "讨论与展望", "结论与展望",
        "背景与必要性", "背景与意义", "研究背景与意义", "现状与缺口", "研究现状与存在问题",
        "进度与组织", "效益与前景", "可行性与基础", "可行性与研究基础", "研究基础与可行性",
        "原则与思路", "任务与建设内容", "架构与流程", "计划与保障", "问题与对策", "问题与建议",
    }
    yu_nonstd = [item for item in yu if item.split("：", 1)[-1] not in STANDARD_YU]

    def block(name: str, hint: str, items: list[str], hint_key: str | None = None) -> None:
        nonlocal found
        if items:
            found = True
            guide = rules_hints.format_hint(hint_key) if hint_key else [hint]
            out.extend([f"### {name}（{len(items)} 处）", ""] + guide + [""] + items[:20] + [""])

    block("话题加角度", "", topic, "heading_topic")
    block("下级标题用\"的\"复挂上级主题词", "", restate, "heading_restate")
    block("理论腔收尾", "", theory, "heading_theory")
    block("教科书和口号式标题", "", slogan, "heading_slogan")
    if repeats:
        block("每章挂同名小结", "小结只放在需要归纳多项内容的地方", [f"- {t}" for t in repeats])
    if other_de and len(other_de) / len(heads) > max(2 * a_de, 0.05):
        block(f"其他非修饰性的\"的\"（基线占比 {a_de:.0%}）", "", other_de, "heading_topic")
    if (len(yu_nonstd) >= 3 and len(yu_nonstd) / len(heads) > 0.15) or (len(yu) - 2 * a_yu * len(heads) >= 3):
        show_yu = yu_nonstd if yu_nonstd else yu
        block(f"并列\"与\"偏多（自拟 {len(yu_nonstd)}/{len(heads)} = {len(yu_nonstd) / len(heads):.0%}，基线全部标题 {a_yu:.0%}）",
              "", show_yu, "heading_yu")
    if not found:
        out.extend(["没有发现。", ""])
    return out


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def load_corpus(genre: str) -> list[str]:
    if genre == "general":
        texts = []
        for g in ("paper", "proposal"):
            texts.extend(load_corpus(g))
        return texts
    folder = SKILL_ROOT / "maintenance" / "corpus" / genre
    mpath = folder / "manifest.json"
    if not mpath.exists():
        return []
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    texts = []
    for item in manifest.get("items", []):
        tpath = folder / item["text_file"]
        if not tpath.exists():
            continue
        raw = tpath.read_text(encoding="utf-8")
        raw = re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.S)
        body = [line for line in raw.splitlines() if not line.startswith("#") and not line.startswith("|")]
        texts.append("\n".join(body))
    return texts


def analyze_colons(numbered: list[tuple[int, str]]) -> tuple[int, list[str]]:
    """区分结构性字段/条目标签冒号与正文散文冒号，返回 (需扣除的字段标签冒号数, 冒号后只接一句的误用列表)。"""
    label_counts: Counter[str] = Counter()
    line_labels: dict[int, tuple[str, str]] = {}
    for idx, (_, line) in enumerate(numbered):
        m = re.search(r"[：:]", line)
        if m:
            head = line[:m.start()]
            hm = FIELD_LABEL_HEAD.match(head)
            if hm:
                lbl = hm.group(1)
                label_counts[lbl] += 1
                line_labels[idx] = (lbl, head)

    field_colons = 0
    colon_hits = []
    for idx, (n, line) in enumerate(numbered):
        first_colon_pos = None
        m0 = re.search(r"[：:]", line)
        if m0:
            first_colon_pos = m0.start()
        for m in re.finditer(r"[：:]", line):
            head, tail = line[:m.start()], line[m.end():]
            tail_clean = re.sub(r"^\*+\s*", "", tail).lstrip()
            if m.start() == first_colon_pos and idx in line_labels:
                lbl, raw_head = line_labels[idx]
                is_marked = bool(re.search(r"[（(\d一二三四五六七八九十\*]", raw_head))
                has_adj = (idx - 1 in line_labels) or (idx + 1 in line_labels)
                if lbl not in PROSE_RHETORIC_LABELS and (
                    is_marked or has_adj or label_counts[lbl] >= 2 or lbl in META_LABELS
                ):
                    field_colons += 1
                    continue
            if (head.count("（") > head.count("）")
                    or head.count("(") > head.count(")")
                    or head.count("[") > head.count("]")):
                continue
            if re.search(r"\d$", head) and re.match(r"\d", tail_clean):
                continue
            if re.search(r"\[[JMCDRP]\]|\b(?:19|20)\d{2}\b.*(?:\d+\(\d+\)|p\.\d)", line):
                continue
            if tail_clean.startswith(("“", "\"", "「", "『")) or re.match(r"^[^。！？]{0,6}[“\"「]", tail_clean):
                continue
            if not re.search(r"[。！？!?]", line) and len(compact(line)) <= 45:
                field_colons += 1
                continue
            clause = re.split(r"[。！？]", tail_clean)[0]
            if (len(re.findall(r"[一-鿿]", clause)) >= 8 and not re.search(r"[、；;]", clause)
                    and not re.search(r"(包括|如下|以下|分别|主要有|具体|为|指|即)$", head) and tail_clean):
                colon_hits.append(f"- 第 {n} 行：{line.strip()[:60]}")
    return field_colons, colon_hits


def prose_colon_count(text: str) -> int:
    numbered = [(i + 1, line) for i, line in enumerate(text.splitlines()) if line.strip()]
    field_colons, _ = analyze_colons(numbered)
    total = len(re.findall(r"[：:]", text, flags=re.M))
    return max(0, total - field_colons)


def body_lines(text: str) -> list[str]:
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
    out, in_code = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code or HEADING_RE.match(line) or line.lstrip().startswith(("|", ">")):
            continue
        if re.match(r"^\s*\[\d+\]", line):
            continue
        stripped = compact(line)
        if stripped and len(re.findall(r"[一-鿿]", stripped)) / len(stripped) < 0.3:
            continue
        out.append(line)
    return out


def per_mille(count: int, text: str) -> float:
    total = len(compact(text))
    return count * 1000 / total if total else 0.0


def percentile(values: list[float], q: float) -> float:
    values = sorted(values)
    pos = (len(values) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def sentences(text: str, genre: str) -> list[str]:
    joined = "\n".join(body_lines(text)).replace("……", "")
    splitter = r"[。！？!?．]"
    joined = joined.replace("\n", "")
    parts = re.split(splitter, joined)
    return [compact(p) for p in parts if len(re.findall(r"[一-鿿]", p)) >= 2 and len(compact(p)) <= 500]


def snippet(line: str, start: int, end: int, width: int = 16) -> str:
    return line[max(0, start - width): end + width].strip()


def find_all(lines: list[tuple[int, str]], pattern: str, limit: int = 15) -> tuple[list[str], str]:
    hits = []
    for n, line in lines:
        for m in re.finditer(pattern, line):
            hits.append(f"- 第 {n} 行：…{snippet(line, m.start(), m.end())}…")
    more = f"- ……另有 {len(hits) - limit} 处" if len(hits) > limit else ""
    return hits[:limit], more


def scan(draft: str, genre: str) -> str:
    corpus = load_corpus(genre)
    defaults = load_default_baselines().get("genres", {})
    default_genre = defaults.get(genre) or defaults.get("general", {})

    all_lines = draft.splitlines()
    kept = set(body_lines(draft))
    numbered = [(i + 1, line) for i, line in enumerate(all_lines) if line in kept]
    body = "\n".join(line for _, line in numbered)
    field_colons, colon_hits = analyze_colons(numbered)

    base_desc = f"个人语料 {len(corpus)} 篇" if corpus else "内置默认数值基线（导入个人语料后自动切换）"
    if genre == "general":
        intro = (
            f"未建档正式文稿扫描：对照{base_desc}检查通用 AI 腔与散文语域偏离；"
            "不套用论文或课题的句长分布、长句占比、段首先报数、章首导语及建设类动词偏少基线。"
            "外部锁定的指标专名与规程规范文档的固定字段体例优先保留，不要为了迎合统计去删改专名或拆散字段模板。"
        )
    else:
        intro = (
            f"对照{base_desc}。超标项必须压到基线范围内；禁用句式逐条判断，"
            "符合 anti-patterns.md 写明的例外才保留。压的时候重组句子，不要绕着写。"
        )
    out = [f"# 扫描报告（{GENRE_LABELS.get(genre, genre)}）", "", intro, ""]

    if genre in INDEXED_FORMAL:
        out += ["## 结构剖面", ""] + layers.check(draft, genre, corpus)
    if genre in FORMAL:
        out += ["## 标题检查", ""] + heading_check(draft)

    rows, detail, summary = [], [], []
    for name, pattern, min_count, listed in LIMITED:
        if name == "冒号" and genre in FORMAL:
            count = max(0, len(re.findall(pattern, body, flags=re.M)) - field_colons)
        else:
            count = len(re.findall(pattern, body, flags=re.M))

        if corpus:
            if name == "冒号" and genre in FORMAL:
                values = [per_mille(prose_colon_count(t), t) for t in corpus]
            else:
                values = [per_mille(len(re.findall(pattern, t, flags=re.M)), t) for t in corpus]
            med = statistics.median(values)
            upper = max(percentile(values, 0.9), 2 * med)
        else:
            item = default_genre.get("limited", {}).get(name, {"med": 0.0, "upper": 1.0})
            med, upper = float(item["med"]), float(item["upper"])

        mine = per_mille(count, body)
        allowed = upper * len(compact(body)) / 1000
        over = count >= min_count and count - allowed >= 2
        rows.append(f"| {name} | {count} | {mine:.2f} | {med:.2f} | {upper:.2f} | {'超标' if over else ''} |")
        if listed and count:
            summary.append(f"{name} {count}")
        if over and listed:
            hits, more = find_all(numbered, pattern)
            extra = rules_hints.format_hint("limited_pronouns") if name in {"这一", "这/这些/这种等", "它", "其"} else []
            detail += [f"### {name}（{count} 处，基线中位 {med:.2f}/千字）", ""] + (extra + [""] if extra else []) + hits + ([more] if more else []) + [""]

    out += ["本稿计数：" + "，".join(summary), "", "## 限量项", "",
            "| 项 | 本稿次数 | 本稿每千字 | 基线中位 | 超标线 | |", "|---|---:|---:|---:|---:|---|"] + rows + [""]
    if detail:
        out += ["## 超标项逐处位置", ""] + detail

    chars = len(compact(body))
    register = []
    for name, pattern, hint_more, hint_less in REGISTER:
        count = len(re.findall(pattern, body))
        if corpus:
            values = [per_mille(len(re.findall(pattern, t)), t) for t in corpus]
            med = statistics.median(values)
            share = sum(1 for v in values if v > 0) / len(values)
            upper = max(percentile(values, 0.9), 2 * med)
            lower = min(percentile(values, 0.1), med / 2)
        else:
            item = default_genre.get("register", {}).get(name, {"med": 0.0, "upper": 1.0, "lower": 0.0, "share": 0.0})
            med, upper, lower, share = float(item["med"]), float(item["upper"]), float(item["lower"]), float(item["share"])

        if hint_more and count - upper * chars / 1000 >= 2:
            register.append(f"- **{name}偏多**：本稿 {count} 处（{per_mille(count, body):.2f}/千字），基线中位 {med:.2f}/千字。{hint_more}")
        elif genre != "general" and hint_less and share >= 2 / 3 and chars >= 1500 and lower * chars / 1000 - count >= 2:
            register.append(f"- **{name}偏少**：本稿 {count} 处（{per_mille(count, body):.2f}/千字），基线中位 {med:.2f}/千字。{hint_less}")

    reg_intro = (
        "未建档正式文稿只检查是否混入说理散文腔与口语虚词，不要求硬补特定文体的建设类动词。"
        if genre == "general"
        else "稿子和目标正式语域在这些虚词、句式上差得最多。偏多的改掉；偏少的在合适的位置自然用回去，分散到不同句子和句式里，切忌每段机械补同一个词。"
    )
    out += ["## 语域对照", "", reg_intro, ""]
    out += (register or ["没有明显偏离。"]) + [""]

    banned_hint_map = {
        "否定对比（不是 A 而是 B 及其变体）": "negation_contrast",
        "宣传式拔高": "promo_hype",
        "章节位置自指": "chapter_self_ref",
    }
    banned, calibrated = [], []
    for name, pattern, scope, hint in BANNED:
        if scope and genre not in scope:
            continue
        hits, more = find_all(numbered, pattern)
        if not hits:
            continue
        count = len(re.findall(pattern, body, flags=re.M))
        if corpus:
            values = [per_mille(len(re.findall(pattern, t, flags=re.M)), t) for t in corpus]
            share = sum(1 for v in values if v > 0) / len(values)
            upper = max(percentile(values, 0.9), 2 * statistics.median(values))
        else:
            item = default_genre.get("banned", {}).get(name, {"upper": 0.0, "share": 0.0})
            share, upper = float(item["share"]), float(item["upper"])

        hkey = banned_hint_map.get(name)
        guide = rules_hints.format_hint(hkey) if hkey else [hint]
        if share >= 1 / 3:
            if count - upper * chars / 1000 >= 2:
                calibrated += [f"### {name}（{count} 处，基线语料 {share:.0%} 的篇目也用，但本稿超出正常密度）", ""] + guide + [""] + hits + ([more] if more else []) + [""]
            continue
        banned += [f"### {name}（{count} 处）", ""] + guide + [""] + hits + ([more] if more else []) + [""]
    banned += calibrated

    if genre in FORMAL:
        slogans = []
        for n, line in numbered:
            text = line.strip()
            if len(compact(text)) < 40:
                continue
            last = [s for s in re.split(r"(?<=[。！？])", text) if s.strip()][-1]
            if SLOGAN_END.search(last):
                slogans.append(f"- 第 {n} 行：{last.strip()[:80]}")
        if slogans:
            banned += [f"### 段尾判断句（{len(slogans)} 处）", ""] + rules_hints.format_hint("slogan_end") + [""] + slogans[:15] + [""]

        if colon_hits:
            banned += [f"### 冒号后面只接一句话（{len(colon_hits)} 处）", ""] + rules_hints.format_hint("colon_single") + [""] + colon_hits[:15] + [""]

    out += ["## 禁用句式", ""] + (banned or ["没有发现。", ""])

    structure = []
    if genre == "paper":
        prev, stacked = None, []
        for i, line in enumerate(all_lines):
            if not line.strip():
                continue
            if HEADING_RE.match(line):
                if line.lstrip().startswith("# "):
                    prev = None
                    continue
                if prev is not None:
                    stacked.append(f"- 第 {prev + 1} 行：{all_lines[prev].strip()} → {line.strip()}")
                prev = i
            else:
                prev = None
        if stacked:
            structure += [f"### 标题下面直接接标题（{len(stacked)} 处）", "", "大章需要导语时补写，说清这一章为什么拆成这几节", ""] + stacked + [""]
    if genre in {"paper", "proposal"}:
        short = []
        for idx, (n, line) in enumerate(numbered):
            text = line.strip()
            if (not text or text.startswith(("-", "*", "```"))
                    or re.match(r"\d+[.、)]|（[\d一二三四五六七八九十]+）", text)
                    or re.match(r"^\*{0,2}[一-鿿A-Za-z0-9]{1,12}\*{0,2}[：:]", text)):
                continue
            first = re.split(r"(?<=[。！？])", text)[0]
            if first.endswith("。") and len(compact(first)) <= 20 and len(compact(text)) > len(compact(first)):
                short.append(f"- 第 {n} 行：{first}")
        if short:
            structure += [f"### 十几个字加句号开段（{len(short)} 处）", "", "不是在下定义或给结论，就写成承载完整判断的长句", ""] + short[:15] + [""]

    seq = sentences(draft, genre)
    runs = [f"- {a}。{b}。" for a, b in zip(seq, seq[1:]) if len(a) <= 10 and len(b) <= 10]
    if runs:
        structure += [f"### 超短句连发（{len(runs)} 处）", "", "留下真正起作用的那句，其余并回带逗号的完整句", ""] + runs[:15] + [""]

    out += ["## 结构检查", ""] + (structure or ["没有发现。", ""])
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="交付前的机械扫描")
    parser.add_argument("draft", type=Path)
    parser.add_argument("--genre", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = scan(args.draft.read_text(encoding="utf-8"), args.genre)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
