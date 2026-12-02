#!/usr/bin/env python3
"""Build a section-aware paper corpus from text-layer PDFs.

The complete corpus is an offline evidence layer for statistics and rule checks.
It is not loaded into writing prompts. Curated samples/paper remain the
online voice-anchor layer used by voice_lock.md.

Usage:
    python scripts/paper_corpus.py build --source <pdf-directory>
    python scripts/paper_corpus.py inspect
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import re
import statistics
import sys
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

from pypdf import PdfReader


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

logging.getLogger("pypdf").setLevel(logging.ERROR)


SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = SKILL_ROOT / "maintenance" / "corpus" / "paper"

CJK = r"\u3400-\u4dbf\u4e00-\u9fff"
SENTENCE_END = "。！？"
LINE_END = "。！？；："

FRONT_MATTER_PREFIXES = (
    "收稿日期",
    "基金项目",
    "第一作者",
    "通信作者",
    "作者简介",
    "引用格式",
    "中图分类号",
    "文献标志码",
)

STOP_PREFIXES = ("参考文献", "references")

FUNCTION_KEYWORDS = {
    "abstract": ("摘要", "abstract"),
    "introduction": ("引言", "绪论", "研究背景", "问题提出", "introduction"),
    "literature_review": ("文献综述", "相关研究", "研究进展", "国内外研究", "理论基础", "review"),
    "results_analysis": ("结果", "实证", "实验", "验证", "分析", "results"),
    "case_application": ("案例", "应用", "实践", "场景", "case", "application"),
    "conclusion_discussion": ("结论", "结语", "讨论", "展望", "conclusion", "discussion"),
    "method_framework": (
        "方法",
        "技术",
        "模型",
        "算法",
        "体系",
        "框架",
        "架构",
        "机制",
        "构建",
        "方案",
        "method",
        "framework",
    ),
}

UNNUMBERED_HEADINGS = {
    "摘要": "abstract",
    "引言": "introduction",
    "绪论": "introduction",
    "研究背景": "introduction",
    "文献综述": "literature_review",
    "相关研究": "literature_review",
    "研究方法": "method_framework",
    "方法": "method_framework",
    "结果": "results_analysis",
    "结果与分析": "results_analysis",
    "讨论": "conclusion_discussion",
    "结论": "conclusion_discussion",
    "结论与讨论": "conclusion_discussion",
    "结语": "conclusion_discussion",
    "结语与展望": "conclusion_discussion",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_line(value: str) -> str:
    value = unicodedata.normalize("NFC", value).replace("\u00ad", "")
    value = value.replace("\u200b", "").replace("\ufeff", "")
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(rf"(?<=[{CJK}])\s+(?=[{CJK}])", "", value)
    value = re.sub(rf"(?<=[{CJK}])\s+(?=[，。！？；：、）】》])", "", value)
    value = re.sub(rf"(?<=[（【《])\s+(?=[{CJK}])", "", value)
    value = re.sub(r"\[\s*\d+(?:\s*[-,，]\s*\d+)*\s*\]", "", value)
    value = re.sub(r"\s+([，。！？；：、）】》])", r"\1", value)
    value = re.sub(r"([（【《])\s+", r"\1", value)
    return value.strip()


def compact(value: str) -> str:
    return re.sub(r"\s+", "", normalize_line(value)).lower()


def cjk_count(value: str) -> int:
    return len(re.findall(rf"[{CJK}]", value))


def is_noise_line(value: str) -> bool:
    lowered = value.lower()
    if not value:
        return True
    if any(value.startswith(prefix) for prefix in FRONT_MATTER_PREFIXES):
        return True
    if "doi:" in lowered or "http://" in lowered or "https://" in lowered or "www." in lowered:
        return True
    if "e-mail" in lowered or "email" in lowered:
        return True
    if re.fullmatch(r"[-—_·•.\d\s]+", value):
        return True
    if re.match(r"^(?:图|表)\s*\d", value, re.IGNORECASE):
        return True
    if re.match(r"^(?:fig|table)\.?\s*\d", lowered):
        return True
    if cjk_count(value) == 0 and len(value) > 20:
        return True
    return False


def find_repeated_page_lines(page_lines: list[list[str]]) -> set[str]:
    counter: Counter[str] = Counter()
    for lines in page_lines:
        unique = {compact(line) for line in lines if line.strip()}
        counter.update(unique)
    threshold = max(3, math.ceil(len(page_lines) * 0.4))
    return {
        line
        for line, count in counter.items()
        if count >= threshold and 2 <= len(line) <= 80
    }


def classify_heading(title: str, fallback: str = "body") -> str:
    lowered = compact(title)
    for function_name, keywords in FUNCTION_KEYWORDS.items():
        if any(keyword in lowered for keyword in keywords):
            return function_name
    return fallback


def parse_heading(value: str) -> tuple[str, str] | None:
    clean = normalize_line(value)
    dense = re.sub(r"\s+", "", clean)
    if not dense or len(dense) > 55:
        return None
    if any(char in dense for char in "。！？；"):
        return None

    exact = re.sub(r"[：:]$", "", dense)
    if exact.lower() in UNNUMBERED_HEADINGS:
        return UNNUMBERED_HEADINGS[exact.lower()], exact

    match = re.match(r"^([0-9](?:[.．][0-9]+){0,3})[、.．\s]*(.{1,32})$", clean)
    if not match:
        return None
    number = match.group(1)
    title = match.group(2).strip("：:")
    if not title or cjk_count(title) < 2 or re.search(r"[，,%~≈=]", title):
        return None
    if re.match(r"^[a-z0-9]", title):
        return None
    if re.search(r"(?:同样|尽管|由于|如图|数据集|然后|表明|因此)", title):
        return None
    if title.endswith((".", "。")):
        return None
    return classify_heading(title), f"{number} {title}"


def append_line(parts: list[str], value: str) -> None:
    if not value:
        return
    if not parts:
        parts.append(value)
        return
    separator = "\n\n" if parts[-1][-1:] in LINE_END else ""
    parts.append(separator + value)


def extract_pdf(path: Path) -> dict:
    reader = PdfReader(path)
    raw_pages: list[str] = []
    page_lines: list[list[str]] = []
    failures: list[dict] = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:  # pragma: no cover - diagnostic path
            text = ""
            failures.append({"page": page_number, "error": type(exc).__name__})
        raw_pages.append(text)
        page_lines.append(text.splitlines())

    repeated = find_repeated_page_lines(page_lines)
    lines: list[str] = []
    started = False
    stopped = False
    excluded = 0

    for page in page_lines:
        for raw_line in page:
            value = normalize_line(raw_line)
            dense = compact(value)
            if not value or dense in repeated or is_noise_line(value):
                excluded += 1
                continue
            if any(dense.startswith(prefix) for prefix in STOP_PREFIXES):
                stopped = True
                break
            if not started:
                abstract_at = dense.find("摘要")
                if abstract_at < 0:
                    excluded += 1
                    continue
                started = True
                visible_at = value.find("摘要")
                if visible_at >= 0:
                    value = value[visible_at:]
            if value.startswith("关键词") or value.lower().startswith("keywords"):
                excluded += 1
                continue
            lines.append(value)
        if stopped:
            break

    if not started:
        raise ValueError("No Chinese abstract marker found")

    sections: list[dict] = []
    current = {"function": "abstract", "heading": "摘要", "parts": []}
    sections.append(current)

    for line in lines:
        dense = re.sub(r"\s+", "", line)
        if dense.startswith("摘要"):
            remainder = re.sub(r"^摘要[：:]?", "", line).strip()
            append_line(current["parts"], remainder)
            continue
        heading = parse_heading(line)
        if heading:
            function_name, title = heading
            current = {"function": function_name, "heading": title, "parts": []}
            sections.append(current)
            continue
        append_line(current["parts"], line)

    cleaned_sections = []
    for section in sections:
        text = "".join(section["parts"]).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if cjk_count(text) < 20:
            continue
        cleaned_sections.append(
            {
                "function": section["function"],
                "heading": section["heading"],
                "text": text,
                "text_chars": len(re.sub(r"\s+", "", text)),
                "cjk_chars": cjk_count(text),
            }
        )

    if not cleaned_sections:
        raise ValueError("No usable sections extracted")

    full_text = "\n\n".join(section["text"] for section in cleaned_sections)
    page_chars = [len(re.sub(r"\s+", "", text)) for text in raw_pages]
    return {
        "pages": len(reader.pages),
        "raw_text_chars": sum(page_chars),
        "blank_pages": sum(count < 20 for count in page_chars),
        "page_char_median": statistics.median(page_chars) if page_chars else 0,
        "replacement_chars": full_text.count("\ufffd"),
        "extract_failures": failures,
        "repeated_lines_removed": len(repeated),
        "excluded_lines": excluded,
        "sections": cleaned_sections,
        "clean_text_chars": len(re.sub(r"\s+", "", full_text)),
        "clean_cjk_chars": cjk_count(full_text),
    }


def render_paper_markdown(source: Path, digest: str, extraction: dict) -> str:
    lines = [
        "---",
        f"source_file: {json.dumps(source.name, ensure_ascii=False)}",
        f"sha256: {digest}",
        f"pages: {extraction['pages']}",
        "paragraph_boundaries: unreliable_from_pdf",
        "---",
        "",
        f"# {source.stem}",
        "",
    ]
    for section in extraction["sections"]:
        lines.extend(
            [
                f"## {section['function']} | {section['heading']}",
                "",
                section["text"],
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def build_corpus(source: Path, output: Path) -> None:
    if not source.exists() or not source.is_dir():
        raise SystemExit(f"Source directory not found: {source}")
    pdfs = sorted(source.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDFs found in: {source}")

    output.mkdir(parents=True, exist_ok=True)
    items = []
    failed = []
    seen_hashes: set[str] = set()

    for pdf in pdfs:
        digest = sha256(pdf)
        if digest in seen_hashes:
            failed.append({"source_file": pdf.name, "reason": "duplicate_sha256"})
            continue
        seen_hashes.add(digest)
        try:
            extraction = extract_pdf(pdf)
        except Exception as exc:
            failed.append({"source_file": pdf.name, "reason": str(exc)})
            continue

        text_file = f"{digest[:12]}.md"
        (output / text_file).write_text(
            render_paper_markdown(pdf, digest, extraction), encoding="utf-8"
        )
        functions = Counter(section["function"] for section in extraction["sections"])
        items.append(
            {
                "source_file": pdf.name,
                "source_path": str(pdf),
                "sha256": digest,
                "text_file": text_file,
                "authorship_status": "user_confirmed_collection; contribution_share_unverified",
                "pages": extraction["pages"],
                "raw_text_chars": extraction["raw_text_chars"],
                "clean_text_chars": extraction["clean_text_chars"],
                "clean_cjk_chars": extraction["clean_cjk_chars"],
                "blank_pages": extraction["blank_pages"],
                "replacement_chars": extraction["replacement_chars"],
                "extract_failures": extraction["extract_failures"],
                "repeated_lines_removed": extraction["repeated_lines_removed"],
                "excluded_lines": extraction["excluded_lines"],
                "section_count": len(extraction["sections"]),
                "functions": dict(functions),
                "headings": [section["heading"] for section in extraction["sections"]],
            }
        )

    manifest = {
        "generated_on": date.today().isoformat(),
        "source_directory": str(source),
        "corpus_role": "offline_distribution_and_rule_evidence",
        "prompt_loading": "forbidden; use samples/paper via genres/paper.md",
        "paragraph_boundaries": "unreliable_from_pdf; use curated samples for paragraph-start metrics",
        "paper_count": len(items),
        "clean_text_chars": sum(item["clean_text_chars"] for item in items),
        "clean_cjk_chars": sum(item["clean_cjk_chars"] for item in items),
        "items": items,
        "failed": failed,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Built {len(items)} papers in {output}")
    print(f"Clean text characters: {manifest['clean_text_chars']}")
    if failed:
        print(f"Failed or skipped: {len(failed)}")


def inspect_corpus(output: Path) -> None:
    manifest_path = output / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"Manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and inspect the paper corpus")
    subparsers = parser.add_subparsers(dest="action", required=True)

    build_parser = subparsers.add_parser("build", help="extract and section text-layer PDFs")
    build_parser.add_argument("--source", type=Path, required=True, help="directory containing PDFs")
    build_parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)

    inspect_parser = subparsers.add_parser("inspect", help="print the active corpus manifest")
    inspect_parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)

    args = parser.parse_args()
    if args.action == "build":
        build_corpus(args.source.resolve(), args.output.resolve())
    else:
        inspect_corpus(args.output.resolve())


if __name__ == "__main__":
    main()
