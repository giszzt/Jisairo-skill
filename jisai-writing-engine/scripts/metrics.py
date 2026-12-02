#!/usr/bin/env python3
"""Generate a genre baseline from two complementary layers.

Layer 1: complete cleaned texts in maintenance/corpus/<genre>. This layer owns
sentence, punctuation, and lexical distributions and is never prompt-loaded.

Layer 2: curated functional paragraphs in samples/<genre>. This layer owns
paragraph-start observations and remains the prompt-facing voice-anchor index.

Usage:
    python scripts/metrics.py --genre paper --output maintenance/baselines/paper.md
    python scripts/metrics.py --genre proposal --output maintenance/baselines/proposal.md
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


SKILL_ROOT = Path(__file__).resolve().parent.parent
GENRE_LABELS = {"paper": ("学术论文", "论文"), "proposal": ("课题研究", "样本")}
GENRE = "paper"
GENRE_NAME, UNIT = GENRE_LABELS[GENRE]
DEFAULT_CORPUS = SKILL_ROOT / "maintenance" / "corpus" / GENRE
SAMPLES_DIR = SKILL_ROOT / "samples" / GENRE

PUNCTUATION = {
    "冒号": "：",
    "破折号": "——",
    "分号": "；",
    "括号": "（",
    "顿号": "、",
}


GENRE_NOTES = {
    "paper": {
        "corpus_note": "PDF 提取能可靠恢复句子和部分章节标题，但不能稳定恢复原始段落边界。因此，完整语料不用于计算段首句，也不直接作为写作样本；段落级判断仍以功能样本层为准。论文均来自作者确认的个人论文目录，但多作者论文的具体执笔比例未单独标注，论文间范围用于暴露合作写作或期刊编辑造成的差异。",
        "samples_note": "功能样本按摘要、引言、综述收束、方法、案例、结果、结论和跨结构手法组织。它们不是总体频率样本，而是回答“某种写法出现在哪里、承担什么功能”的结构证据。",
        "rules": [
            "句长、标点和句式密度优先使用完整语料层；段首句、段落结构和功能写法使用精选样本层。",
            "扫描时先看写法是否超出论文间正常范围，再判断它在当前位置是否有实际功能；单次出现不自动构成违规。",
            "功能位之间存在自然差异。摘要、方法、案例和结论不得被同一组句长或结构模板强行拉齐。",
            "多作者论文的执笔比例尚未分层；若某项指标论文间差异很大，先保留范围，不把合并均值升级成硬规则。",
            "新论文进入目录后先重建 corpus，再生成本文件；功能样本只在出现新的结构类型或更具代表性的段落时更新。",
            "功能样本有意富集结构清楚、适合示范的段落，因此可用于判断某种写法出现的位置和作用，禁止用其词频代替完整语料的总体密度。",
        ],
    },
    "proposal": {
        "corpus_note": "语料覆盖申报书、结题工作报告和委托技术研究报告三种形态，子类型列已标出。docx 与 doc 样本的段落边界可靠，PDF 样本按行重排，段落边界不可靠，因此段首句只取自功能样本层。样本篇幅差异极大，单篇最长者占合并语料四成以上，判断任何指标都必须同时看样本间范围，不能只看合并值。样本由作者提供为参照集，多人协作撰写的执笔比例未单独标注。",
        "samples_note": "功能样本按研究背景、研究现状、研究目标、研究内容、关键问题、技术路线、创新点、预期成果、可行性与研究基础等功能位组织。它们不是总体频率样本，而是回答“某种写法出现在哪个功能位、承担什么作用”的结构证据。",
        "rules": [
            "句长、标点和句式密度优先使用完整语料层；段首句、段落结构和功能写法使用精选样本层。",
            "扫描时先看写法是否超出样本间正常范围，再判断它在当前功能位是否有实际功能；单次出现不自动构成违规。",
            "功能位之间差异极大。研究背景的连贯长段与研究内容的子条目列表不得被同一组句长指标强行拉齐，标点密度尤其如此。",
            "顿号与括号的高密度是本文体的正常形态，来自要素并列与中英文术语对照，不按论文标准判超标。",
            "申报型、结题型与委托报告型的时态与口径不同，任何指标出现双峰时先按形态分层，再判断是否越界。",
            "新样本进入目录后先重建 corpus，再生成本文件；功能样本只在出现新的功能位或更具代表性的段落时更新。",
        ],
    },
}

WECHAT_SENTENCE_BREAK = re.compile(r"[。！？!?]+|\n")
WECHAT_SKIP_LINE = re.compile(r"^(#|[-*|`>]|\d+[.、)]\s|https?://)")


def wechat_sentences(text: str) -> list[str]:
    """Sentences for WeChat text: line breaks also end a sentence; headings and code-like lines skipped."""
    kept_lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line or WECHAT_SKIP_LINE.match(line) or "http" in line:
            continue
        if len(line) <= 18 and not re.search(r"[。！？!?，,：:；;、…]", line):
            continue
        kept_lines.append(line)
    sentences = []
    for part in WECHAT_SENTENCE_BREAK.split("\n".join(kept_lines).replace("……", "")):
        bare = re.sub(r"[\s\W_]+", "", part)
        if re.search(r"[㐀-鿿]", bare):
            sentences.append(bare)
    return sentences


def wechat_section(papers: list[dict], manifest: dict) -> list[str]:
    texts = ["\n".join(section["text"] for section in paper["sections"]) for paper in papers]
    all_lengths, runs, total_pairs = [], 0, 0
    single_paragraphs = paragraph_total = 0
    for text in texts:
        lengths = [len(sentence) for sentence in wechat_sentences(text)]
        all_lengths.extend(lengths)
        for previous, current in zip(lengths, lengths[1:]):
            total_pairs += 1
            runs += previous <= 10 and current <= 10
        for line in text.splitlines():
            line = line.strip()
            if not line or WECHAT_SKIP_LINE.match(line) or len(line) <= 18 and not re.search(r"[。！？!?，,]", line):
                continue
            paragraph_total += 1
            single_paragraphs += len(re.findall(r"[。！？!?]+", line.rstrip("。！？!? "))) == 0
    stats = distribution(all_lengths)
    share = lambda limit: 100 * sum(value <= limit for value in all_lengths) / len(all_lengths)
    full_text = "\n".join(texts)
    total_chars = compact_length(full_text)
    marks = {"感叹号": r"[！!]", "省略号": r"……|\.\.\.", "问号": r"[？?]"}
    lines = [
        "",
        "## 八、公众号专项：句长、超短句与单句段",
        "",
        "本节用公众号专用切分：换行也视为句子边界，小标题、代码行与链接行不计入。句长按去标点后字符数计。它是本文体 S3/S6 扫描的唯一基线。",
        "",
        "| 指标 | 数值 |",
        "|---|---:|",
        f"| 句子数 | {stats['n']} |",
        f"| 句长中位数 | {stats['median']} |",
        f"| P10 / P90 | {stats['p10']} / {stats['p90']} |",
        f"| ≤7 字句占比 | {share(7):.1f}% |",
        f"| ≤10 字句占比 | {share(10):.1f}% |",
        f"| ≤15 字句占比 | {share(15):.1f}% |",
        f"| 相邻两句都 ≤10 字的比例 | {100 * runs / total_pairs:.1f}% |",
        f"| 单句段比例 | {100 * single_paragraphs / paragraph_total:.1f}% |",
        "",
        "| 标点 | 合并语料（每千字） | 各文章中位数 |",
        "|---|---:|---:|",
    ]
    for label, pattern in marks.items():
        per_text = [per_mille(len(re.findall(pattern, text)), compact_length(text)) for text in texts]
        lines.append(f"| {label} | {per_mille(len(re.findall(pattern, full_text)), total_chars):.2f} | {statistics.median(per_text):.2f} |")

    groups: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for paper, text in zip(papers, texts):
        groups[paper["item"].get("subtype", "未标注")].append((paper["item"], text))
    lines.extend([
        "",
        "按子类型分层。分享率 = 分享数 / 阅读数，采集时累计值，文章天龄不同，只看量级。",
        "",
        "| 子类型 | 篇数 | 字数中位 | 句长中位 | ≤10 字句占比 | 分享率中位 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for subtype, members in sorted(groups.items(), key=lambda pair: -len(pair[1])):
        lengths = [len(s) for _, text in members for s in wechat_sentences(text)]
        rates = [item["share_rate"] for item, _ in members if item.get("share_rate") is not None]
        lines.append(
            f"| {subtype} | {len(members)} | {statistics.median(item['clean_text_chars'] for item, _ in members):.0f} "
            f"| {statistics.median(lengths):.0f} | {100 * sum(v <= 10 for v in lengths) / len(lengths):.1f}% "
            f"| {100 * statistics.median(rates):.1f}% |"
        )
    return lines


def percentile(values: list[int], fraction: float) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    return ordered[int((len(ordered) - 1) * fraction)]


def distribution(values: list[int]) -> dict:
    if not values:
        return {"n": 0, "mean": 0, "median": 0, "p10": 0, "p90": 0}
    return {
        "n": len(values),
        "mean": round(statistics.mean(values), 1),
        "median": round(statistics.median(values), 1),
        "p10": percentile(values, 0.10),
        "p90": percentile(values, 0.90),
    }


def compact_length(value: str) -> int:
    return len(re.sub(r"\s+", "", value))


def split_sentences(value: str) -> list[str]:
    parts = re.split(r"[。！？]", value.replace("……", ""))
    sentences = []
    for part in parts:
        cleaned = re.sub(r"\s+", "", part)
        cjk_count = len(re.findall(r"[\u3400-\u9fff]", cleaned))
        if cjk_count >= 5 and len(cleaned) <= 500:
            sentences.append(cleaned)
    return sentences


def per_mille(count: int, total_chars: int) -> float:
    return round(count * 1000 / total_chars, 2) if total_chars else 0.0


def punctuation_count(text: str, label: str, token: str) -> int:
    if label == "破折号":
        return len(re.findall(r"——|—", text))
    if label == "括号":
        return len(re.findall(r"[（(]", text))
    if label == "冒号":
        return len(re.findall(r"[：:]", text))
    if label == "分号":
        return len(re.findall(r"[；;]", text))
    return text.count(token)


def extract_curated_paragraphs() -> list[tuple[str, str]]:
    paragraphs = []
    for path in sorted(SAMPLES_DIR.glob("*.md")):
        if path.name == "INDEX.md":
            continue
        in_case = False
        buffer = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                in_case = line.startswith("## 案例")
            if in_case and line.startswith(">"):
                text = line.lstrip(">").strip()
                if text:
                    buffer.append(text)
                elif buffer:
                    paragraphs.append((path.name, "".join(buffer)))
                    buffer = []
            elif buffer:
                paragraphs.append((path.name, "".join(buffer)))
                buffer = []
        if buffer:
            paragraphs.append((path.name, "".join(buffer)))
    return paragraphs


def parse_corpus_markdown(path: Path) -> list[dict]:
    sections = []
    current = None
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^## ([a-z_]+) \| (.+)$", line)
        if match:
            if current:
                current["text"] = "\n".join(current["parts"]).strip()
                sections.append(current)
            current = {
                "function": match.group(1),
                "heading": match.group(2),
                "parts": [],
            }
        elif current is not None:
            current["parts"].append(line)
    if current:
        current["text"] = "\n".join(current["parts"]).strip()
        sections.append(current)
    for section in sections:
        section.pop("parts", None)
    return sections


def load_corpus(corpus_dir: Path) -> tuple[dict, list[dict]]:
    manifest_path = corpus_dir / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"Corpus manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    papers = []
    for item in manifest.get("items", []):
        text_path = corpus_dir / item["text_file"]
        papers.append({"item": item, "sections": parse_corpus_markdown(text_path)})
    if not papers:
        raise SystemExit("Corpus manifest has no active papers")
    return manifest, papers


def lexical_counts(text: str) -> dict[str, int]:
    return {
        '"这"族指示词': text.count("这"),
        "它/其": text.count("它") + len(re.findall(r"其(?=[一-鿿])", text)),
        "这使得/这也使得": len(re.findall(r"这(?:也)?使得", text)),
        "综上所述/综上": text.count("综上"),
        "总体而言": text.count("总体而言"),
        "然而": text.count("然而"),
        "因此": text.count("因此"),
        "以期": text.count("以期"),
        "不是…而是/并非…而是": len(re.findall(r"(?:并?非|不是).{0,30}而是", text)),
        "一方面/另一方面": text.count("一方面"),
        "首先/其次/再者": len(re.findall(r"首先|其次|再者", text)),
    }


def range_text(values: list[float]) -> str:
    if not values:
        return "—"
    return f"{min(values):.2f}–{max(values):.2f}"


def build_report(corpus_dir: Path) -> str:
    manifest, papers = load_corpus(corpus_dir)
    curated = extract_curated_paragraphs()

    all_sentences: list[str] = []
    paper_sentence_medians = []
    paper_texts = []

    for paper in papers:
        paper_text = "\n".join(section["text"] for section in paper["sections"])
        paper_texts.append(paper_text)
        sentences = split_sentences(paper_text)
        all_sentences.extend(sentences)
        if sentences:
            paper_sentence_medians.append(statistics.median(map(len, sentences)))
    full_text = "\n".join(paper_texts)
    total_chars = compact_length(full_text)
    sentence_lengths = [len(sentence) for sentence in all_sentences]
    sentence_stats = distribution(sentence_lengths)

    curated_sentence_lengths = []
    curated_first_lengths = []
    for _, paragraph in curated:
        sentences = split_sentences(paragraph)
        curated_sentence_lengths.extend(map(len, sentences))
        if sentences:
            curated_first_lengths.append(len(sentences[0]))
    curated_all_stats = distribution(curated_sentence_lengths)
    curated_first_stats = distribution(curated_first_lengths)
    curated_chars = sum(compact_length(paragraph) for _, paragraph in curated)
    items = manifest.get("items", [])
    SECOND_COLUMN = "子类型" if items and items[0].get("subtype") else "页数"
    curated_by_file: dict[str, list[str]] = defaultdict(list)
    for filename, paragraph in curated:
        curated_by_file[filename].append(paragraph)

    punctuation_rows = []
    for label, token in PUNCTUATION.items():
        pooled = per_mille(punctuation_count(full_text, label, token), total_chars)
        per_paper = [
            per_mille(punctuation_count(text, label, token), compact_length(text))
            for text in paper_texts
        ]
        punctuation_rows.append((label, pooled, statistics.median(per_paper), range_text(per_paper)))

    lexical_total = lexical_counts(full_text)
    paper_lexical = [lexical_counts(text) for text in paper_texts]
    lexical_rows = []
    for label, count in lexical_total.items():
        pooled = per_mille(count, total_chars)
        per_paper = [
            per_mille(item[label], compact_length(text))
            for item, text in zip(paper_lexical, paper_texts)
        ]
        lexical_rows.append((label, pooled, statistics.median(per_paper), range_text(per_paper)))

    lines = [
        f"# {GENRE_NAME}风格定量基线（实测）",
        "",
        f"- **完整语料层：** {manifest['paper_count']} 篇{UNIT}，清洗后 {manifest['clean_text_chars']} 字；用于句长、标点和句式分布",
        f"- **功能样本层：** `samples/{GENRE}/` 中 {len(curated)} 个精选段落、{curated_chars} 字；用于段首句与功能位声音校准",
        f"- **生成方式：** `python scripts/metrics.py --genre {GENRE} --output maintenance/baselines/{GENRE}.md`",
        f"- **测量日期：** {manifest['generated_on']}",
        "",
        f"> 完整{UNIT}与精选样本承担不同职责：完整语料减少人工选样偏差，精选样本保留可靠段落边界和结构功能。写作时不加载完整语料，只按文体卡的选样表取功能样本；`scripts/scan.py` 直接从完整语料现算分布。",
        ">",
        f"> 这些数字描述分布，不是逐句常量。判断偏差同时看总体值、{UNIT}间范围和句子所在功能位；与规则冲突时先检查规则。",
        "",
        "## 一、语料覆盖与使用边界",
        "",
        f"| {UNIT} | {SECOND_COLUMN} | 清洗后字数 |",
        "|---|---:|---:|",
    ]
    for item in manifest["items"]:
        title = item.get("sample_id") or Path(item["source_file"]).stem
        tag = item.get("subtype") or item.get("pages", "—")
        lines.append(
            f"| {title} | {tag} | {item['clean_text_chars']} |"
        )
    lines.extend(
        [
            "",
            GENRE_NOTES[GENRE]["corpus_note"],
            "",
            "## 二、完整语料的句长分布",
            "",
            "| 指标 | 数值 |",
            "|---|---:|",
            f"| 句子数 | {sentence_stats['n']} |",
            f"| 均值 | {sentence_stats['mean']} |",
            f"| 中位数 | {sentence_stats['median']} |",
            f"| P10 | {sentence_stats['p10']} |",
            f"| P90 | {sentence_stats['p90']} |",
            f"| 各{UNIT}句长中位数范围 | {min(paper_sentence_medians):.0f}–{max(paper_sentence_medians):.0f} |",
            "",
            "## 三、功能样本层的结构覆盖",
            "",
            "| 功能样本文件 | 段落数 | 句子数 | 句长中位数 | 段首句中位数 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for filename, paragraphs in sorted(curated_by_file.items()):
        sentences = [sentence for paragraph in paragraphs for sentence in split_sentences(paragraph)]
        first_sentences = [
            split_sentences(paragraph)[0]
            for paragraph in paragraphs
            if split_sentences(paragraph)
        ]
        sentence_stats_for_file = distribution([len(value) for value in sentences])
        first_stats_for_file = distribution([len(value) for value in first_sentences])
        lines.append(
            f"| {filename} | {len(paragraphs)} | {sentence_stats_for_file['n']} | {sentence_stats_for_file['median']} | {first_stats_for_file['median']} |"
        )
    lines.extend(
        [
            "",
            GENRE_NOTES[GENRE]["samples_note"],
            "",
            "## 四、功能样本的段首句基线",
            "",
            "| 指标 | 全部句子 | 段首句 |",
            "|---|---:|---:|",
            f"| 样本量 | {curated_all_stats['n']} | {curated_first_stats['n']} |",
            f"| 均值 | {curated_all_stats['mean']} | {curated_first_stats['mean']} |",
            f"| 中位数 | {curated_all_stats['median']} | {curated_first_stats['median']} |",
            f"| P10 | {curated_all_stats['p10']} | {curated_first_stats['p10']} |",
            f"| P90 | {curated_all_stats['p90']} | {curated_first_stats['p90']} |",
            "",
            "段首句分布只来自人工确认的原文段落。它用于检查“十余字短句加句号开段”等急停口癖，不用于要求每个段落都写成长句。",
            "",
            "## 五、完整语料的标点密度（每千字）",
            "",
            f"| 标点 | 合并语料 | 各{UNIT}中位数 | {UNIT}间范围 |",
            "|---|---:|---:|---:|",
        ]
    )
    for label, pooled, median_value, range_value in punctuation_rows:
        lines.append(f"| {label} | {pooled:.2f} | {median_value:.2f} | {range_value} |")
    lines.extend(
        [
            "",
            "## 六、完整语料的词与句式密度（每千字）",
            "",
            f"| 词/句式 | 合并语料 | 各{UNIT}中位数 | {UNIT}间范围 |",
            "|---|---:|---:|---:|",
        ]
    )
    for label, pooled, median_value, range_value in lexical_rows:
        lines.append(f"| {label} | {pooled:.2f} | {median_value:.2f} | {range_value} |")
    lines.extend(
        [
            "",
            "## 七、执行口径",
            "",
        ]
    )
    for index, rule in enumerate(GENRE_NOTES[GENRE]["rules"], 1):
        lines.append(f"{index}. {rule}")
    if GENRE == "wechat":
        lines.extend(wechat_section(papers, manifest))
    lines.extend(
        [
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate genre style metrics")
    parser.add_argument("--genre", default="paper", choices=sorted(GENRE_LABELS))
    parser.add_argument("--corpus", type=Path, default=None)
    parser.add_argument("--output", type=Path, help="write report to a UTF-8 file")
    args = parser.parse_args()

    global GENRE, GENRE_NAME, UNIT, SAMPLES_DIR
    GENRE = args.genre
    GENRE_NAME, UNIT = GENRE_LABELS[GENRE]
    SAMPLES_DIR = SKILL_ROOT / "samples" / GENRE
    corpus_dir = args.corpus or (SKILL_ROOT / "maintenance" / "corpus" / GENRE)

    report = build_report(corpus_dir.resolve())
    if args.output:
        output = args.output
        if not output.is_absolute():
            output = SKILL_ROOT / output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report, encoding="utf-8")
        print(output.resolve())
    else:
        print(report)


if __name__ == "__main__":
    main()
