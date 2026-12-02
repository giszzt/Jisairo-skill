#!/usr/bin/env python3
"""结构剖面：从全文到句子逐层对照基线，scan.py 调用。

支持双模式基线：
  1. 个人语料模式：当 maintenance/corpus/<genre>/ 存在用户语料时，从完整语料现算句级/全文基线，
     从段落边界可靠的语料与 samples/<genre>/ 现算段落级基线。
  2. 默认基线模式（冷启动）：当用户尚未导入个人语料时，自动加载 scripts/default_baselines.json
     中的默认数值基线，开箱即用。

单独运行可以看一篇稿子的剖面：
    python scripts/layers.py <稿件.md> --genre paper|proposal
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_hints  # noqa: E402
import seams  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINES_PATH = Path(__file__).resolve().parent / "default_baselines.json"
CJK = seams.CJK
# 数量框架："三类""四项任务""两条路线"。正式文体里少先数后填，直接说出各项的名字
FRAME = re.compile(r"[两二三四五六七八九十]\s*(?:个|项|类|种|条|大|方面|方向|层|步|部分|阶段|环节|维度|方式|路线|原则|特征|问题|任务|要素|模式|层级|条件|组|点)")
LONG = 80


def load_default_layer_baseline(genre: str) -> dict | None:
    if not DEFAULT_BASELINES_PATH.exists():
        return None
    data = json.loads(DEFAULT_BASELINES_PATH.read_text(encoding="utf-8"))
    return data.get("genres", {}).get(genre, {}).get("layers")


def cjk_len(s: str) -> int:
    return len(re.findall(rf"[{CJK}]", s))


def percentile(values: list[float], q: float) -> float:
    values = sorted(values)
    pos = (len(values) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def prose_sentences(text: str, genre: str) -> list[str]:
    """提取全文句子用于句长和句法统计。先合并 PDF 视觉断行，再按句末标点切句。"""
    text = re.sub(r"\A---\n.*?\n---\n", "", seams.normalize(text), flags=re.S)
    lines = []
    in_code = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not line or line.startswith(("#", "|", ">", "!", "- ", "* ", "$", "[")):
            continue
        if re.match(r"^(?:图|表)\s*\d", line) or re.match(r"^\[\d+\]", line):
            continue
        stripped = re.sub(r"\s+", "", line)
        if stripped and cjk_len(stripped) / len(stripped) < 0.3:
            continue
        lines.append(line)
    joined = ("\n".join(lines) if genre == "wechat" else "".join(lines)).replace("……", "")
    splitter = r"[。！？!?．\n]" if genre == "wechat" else r"[。！？!?．]"
    parts = re.split(splitter, joined)
    return [p.strip() for p in parts if 4 <= cjk_len(p) <= 500]


def measure(text: str, genre: str) -> dict:
    result = seams.analyse(text, genre)
    paras = [b[1] for b in seams.blocks(text, genre) if b]
    sents = prose_sentences(text, genre)
    if not sents:
        sents = [s for p in paras for s in seams.split_sentences(p)]
    chars = sum(cjk_len(s) for s in sents) or sum(cjk_len(p) for p in paras)
    full_body = "\n".join(paras) if paras else "\n".join(sents)
    r = seams.rates(result)
    splices = [s for s in sents if genre != "wechat" and not seams.is_item(s) and seams.is_comma_splice(s)]
    return {
        "chars": chars,
        "paras": len(paras),
        "frame": len(FRAME.findall(full_body)) * 1000 / chars if chars else 0.0,
        "frame_n": len(FRAME.findall(full_body)),
        "preview": r.get("preview", 0.0),
        "preview_n": sum(p["preview"] for p in result["paras"]),
        "prose_n": r.get("n", 0),
        "first_len": r.get("first_len", 0),
        "sent_len": statistics.median(cjk_len(s) for s in sents) if sents else 0,
        "long": sum(1 for s in sents if cjk_len(s) >= LONG) / len(sents) if sents else 0.0,
        "sents": len(sents),
        "cold_sent": r.get("cold_sent", 0.0),
        "cold_sent_n": r.get("cold_sent_n", 0),
        "sent_pairs": r.get("sent_pairs", 0),
        "splice": len(splices) / len(sents) if sents else 0.0,
        "splice_n": len(splices),
        "splices": splices,
        "result": result,
    }


def load_sample_doc(genre: str) -> str:
    """加载 samples/<genre>/ 里人工核验过的原文段落，作为段落级基线的补充样本。"""
    sdir = SKILL_ROOT / "samples" / genre
    if not sdir.exists():
        return ""
    paras = []
    for f in sorted(sdir.glob("*.md")):
        if f.name in {"revisions.md", "README.md"}:
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            st = line.strip()
            if st.startswith(">"):
                txt = st.lstrip("> ").strip()
                if cjk_len(txt) >= 30 and not txt.startswith("**"):
                    paras.append(txt)
    return "\n\n".join(paras)


def band(values: list[float], low: float = 0.8) -> tuple[float, float, float]:
    """中位数、下限、上限。下限取十分位和中位数的 low 倍里较小的，上限取九十分位和两倍中位里较大的。"""
    med = statistics.median(values)
    return med, min(percentile(values, 0.1), low * med), max(percentile(values, 0.9), 2 * med)


def spread_ok(values: list[float]) -> bool:
    """各篇差得太大时，下限没有意义。"""
    return percentile(values, 0.9) < 2 * max(percentile(values, 0.1), 1e-9)


def _compute_stats(genre: str, corpus: list[str]) -> tuple[dict | None, bool, bool, str]:
    """返回 (stats_dict, judge_sent, judge_para, source_note)。"""
    if corpus:
        all_base = [measure(t, genre) for t in corpus]
        sent_base = [b for b in all_base if b["sents"] >= 15 and 25 <= b["sent_len"] <= 150]
        para_base = [b for b in sent_base if b["prose_n"] >= 10 and b["first_len"] >= 35]
        if len(para_base) < 6:
            sdoc = load_sample_doc(genre)
            if sdoc:
                sm = measure(sdoc, genre)
                if sm["prose_n"] >= 10:
                    para_base.append(sm)
        if not para_base:
            para_base = [b for b in sent_base if b["prose_n"] >= 10]
        if sent_base and para_base:
            fv = [b["frame"] for b in sent_base]
            f_med, _, f_upper = band(fv)
            pv = [b["preview"] for b in para_base]
            p_med, _, p_upper = band(pv)
            fl = [b["first_len"] for b in para_base]
            fl_med, fl_lo, _ = band(fl)
            fl_hi = percentile(fl, 0.9)
            mv = [seams.rates(b["result"])["multi3"] for b in para_base]
            m_med = statistics.median(mv)
            m_hi = max(1.15 * percentile(mv, 0.9), 1.5 * m_med)
            sl = [b["sent_len"] for b in sent_base]
            sl_med, sl_lo, _ = band(sl)
            sl_hi = max(1.15 * percentile(sl, 0.9), 1.25 * sl_med)
            lv = [b["long"] for b in sent_base]
            l_med, l_lo, _ = band(lv, 0.6)
            l_hi = max(1.15 * percentile(lv, 0.9), 1.5 * l_med)
            spv = [b["splice"] for b in sent_base]
            sp_med = statistics.median(spv)
            sp_hi = max(percentile(spv, 0.9), 2 * sp_med, 0.03)
            stats = {
                "frame": {"med": f_med, "upper": f_upper},
                "preview": {"med": p_med, "upper": p_upper},
                "first_len": {"med": fl_med, "lo": fl_lo, "hi": fl_hi, "spread_ok": spread_ok(fl)},
                "multi3": {"med": m_med, "hi": m_hi},
                "sent_len": {"med": sl_med, "lo": sl_lo, "hi": sl_hi, "spread_ok": spread_ok(sl)},
                "long": {"med": l_med, "lo": l_lo, "hi": l_hi, "spread_ok": spread_ok(lv)},
                "splice": {"med": sp_med, "hi": sp_hi},
            }
            note = f"（来自个人语料 {len(sent_base)} 篇）" if len(sent_base) >= 6 else f"（个人语料仅 {len(sent_base)} 篇，下表只列数字、不判超标）"
            return stats, len(sent_base) >= 6, len(para_base) >= 6, note

    default_stats = load_default_layer_baseline(genre)
    if default_stats:
        return default_stats, True, True, "（采用内置默认数值基线；导入个人语料后将自动切换）"
    return None, False, False, ""


def check(draft: str, genre: str, corpus: list[str]) -> list[str]:
    mine = measure(draft, genre)
    stats, judge_sent, judge_para, source_note = _compute_stats(genre, corpus)
    if mine["prose_n"] < 10 or not stats:
        return ["正文段落不足 10 段或无可用结构基线，不做结构剖面。", ""]

    rows, notes = [], []

    # 全文到章节：数量框架
    f_med, f_upper = stats["frame"]["med"], stats["frame"]["upper"]
    over = judge_sent and mine["frame_n"] - f_upper * mine["chars"] / 1000 >= 2
    rows.append(("全文与章节", "数量框架（每千字\"三类、四项、两条路线\"）", f"{mine['frame']:.1f}", f"{f_med:.1f}", f"≤{f_upper:.1f}", "超标" if over else ""))
    if over:
        hits = []
        for line_no, para in (b for b in seams.blocks(draft, genre) if b):
            for m in FRAME.finditer(para):
                hits.append(f"- 第 {line_no} 行：…{para[max(0, m.start() - 14): m.end() + 10]}…")
        notes += [f"### 数量框架（{mine['frame_n']} 处）", "",
                  "成熟正式文体很少先给内容定个数再往里填，章节、段落和句子里通常是直接说出各项的名字。"
                  "数量框架偏多，往往是从全文结构就开始了，契约里各章都拆成整齐的几块，章首报几节，段首报几类，句子再报几条。"
                  "先回到标题树和章首段，看哪些拆分是内容本来就有的，哪些是为了整齐凑的，凑的合并或改成按内容推进。"
                  "留下来的分类，在第一次出现时把各项名字说出来，后文用名字指代，不再反复说\"三类\"\"两条\"。", ""]
        notes += hits[:15] + ([f"- ……另有 {len(hits) - 15} 处"] if len(hits) > 15 else []) + [""]

    # 段落：段首先报数、段首句长、三句以上段落
    p_med, p_upper = stats["preview"]["med"], stats["preview"]["upper"]
    over = judge_para and mine["preview_n"] >= 2 and mine["preview_n"] - max(p_upper, 0.012) * mine["prose_n"] >= 1.5
    rows.append(("段落", "段首先报数（占段落）", f"{mine['preview']:.0%}", f"{p_med:.0%}", f"≤{p_upper:.0%}", "超标" if over else ""))
    if over:
        hits = [p for p in mine["result"]["paras"] if p["preview"]]
        notes += [f"### 段首先报数（{len(hits)} 处）", ""] + rules_hints.format_hint("preview_opening") + [""]
        notes += [f"- 第 {p['line']} 行：{p['first'][:70]}" for p in hits[:15]] + [""]

    fl_med, fl_lo, fl_hi = stats["first_len"]["med"], stats["first_len"]["lo"], stats["first_len"]["hi"]
    short = judge_para and mine["first_len"] < fl_lo and stats["first_len"]["spread_ok"]
    rows.append(("段落", "段首句长中位（字）", f"{mine['first_len']:.0f}", f"{fl_med:.0f}", f"{fl_lo:.0f}–{fl_hi:.0f}", "偏短" if short else ""))
    if short:
        notes += ["段首句偏短，多半是先用一句话下结论或报数，再在后面展开。把这一段和前文的关系、要交代的内容并进首句，不要靠加修饰语拉长。", ""]

    m_mine = seams.rates(mine["result"])["multi3"]
    m_med, m_hi = stats["multi3"]["med"], stats["multi3"]["hi"]
    m_over = judge_para and m_mine > m_hi
    rows.append(("段落", "三句以上的段落（占段落）", f"{m_mine:.0%}", f"{m_med:.0%}", f"≤{m_hi:.0%}", "偏多" if m_over else ""))
    if m_over:
        notes += ["三句以上的段落偏多。把同一主干推理链上被拆碎的结论、依据、作用并回同一个长句；"
                  "但主语已经切换为并列组成部分时，仍保持句号断开，切勿通过机械删句号制造多主语逗号粘连长句。", ""]

    # 句子：句长、长句占比、多主语逗号粘连
    sl_med, sl_lo, sl_hi = stats["sent_len"]["med"], stats["sent_len"]["lo"], stats["sent_len"]["hi"]
    s_short = judge_sent and mine["sent_len"] < sl_lo and stats["sent_len"]["spread_ok"]
    s_long = judge_sent and mine["sent_len"] > sl_hi
    rows.append(("句子", "句长中位（字）", f"{mine['sent_len']:.0f}", f"{sl_med:.0f}", f"{sl_lo:.0f}–{sl_hi:.0f}", "偏短" if s_short else "偏长" if s_long else ""))

    l_med, l_lo, l_hi = stats["long"]["med"], stats["long"]["lo"], stats["long"]["hi"]
    l_short = judge_sent and mine["long"] < l_lo and stats["long"]["spread_ok"]
    l_long = judge_sent and mine["long"] > l_hi
    rows.append(("句子", f"{LONG} 字以上长句占比", f"{mine['long']:.0%}", f"{l_med:.0%}", f"{l_lo:.0%}–{l_hi:.0%}", "偏少" if l_short else "偏多" if l_long else ""))

    sp_med, sp_hi = stats["splice"]["med"], stats["splice"]["hi"]
    sp_over = judge_sent and mine["splice_n"] >= 3 and (mine["splice_n"] - sp_hi * mine["sents"] >= 1.5)
    rows.append(("句子", "多主语逗号粘连（占句子）", f"{mine['splice']:.1%}", f"{sp_med:.1%}", f"≤{sp_hi:.1%}", "超标" if sp_over else ""))

    if sp_over:
        notes += [f"### 多主语逗号粘连（{mine['splice_n']} 句）", ""] + rules_hints.format_hint("comma_splice") + [""]
        notes += [f"- {seams.clip(s, 105)}" for s in mine["splices"][:15]] + [""]

    if s_long or l_long:
        notes += ["句子偏长，常见于为了避开短句把一整段压成一句。长句也是按推理的步子断句的，"
                  "一句走完一条推理链就句号断开，下一句从上一句的落点接着走。改法是在推理换步或主语切换的地方断句，"
                  "不要把并列的几件事、几层意思全串进一个长句。", ""]
    if s_short or l_short:
        notes += ["句子偏短、长句偏少，说明一句只走了一步。正式文体的长句是一句走完一条单一主干推理链，用逗号分层，"
                  "常见的走法是手段到目的（\"通过……，构建……，实现……\"），现象到原因再到对策，对象到它的作用和服务对象。"
                  "改法是把同一主语下本来连着的步骤并成一句（比如一句结论和紧跟着的依据、一个对象和它的作用），"
                  "不要往句子里塞修饰语，也不要把主语不同的并列分句用逗号硬焊在一起。", ""]

    head = f"按层级从上往下看，上层的问题先改，下层的数字常常跟着回来。用词一层见后面的限量项、语域对照和禁用句式。{source_note}"
    order = {"全文与章节": 0, "段落": 1, "句子": 2}
    rows.sort(key=lambda r: order[r[0]])
    out = [head, "",
           "| 层级 | 项 | 本稿 | 基线中位 | 基线范围 | |", "|---|---|---:|---:|---:|---|"]
    out += [f"| {a} | {b} | {c} | {d} | {e} | {f} |" for a, b, c, d, e, f in rows]
    out += [""] + notes
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="从全文到句子的结构剖面")
    parser.add_argument("draft", type=Path)
    parser.add_argument("--genre", required=True, choices=["paper", "proposal"])
    args = parser.parse_args()
    import scan  # noqa: E402
    print("\n".join(check(args.draft.read_text(encoding="utf-8"), args.genre, scan.load_corpus(args.genre))))


if __name__ == "__main__":
    main()
