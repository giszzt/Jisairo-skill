#!/usr/bin/env python3
"""Build the proposal corpus from a directory of source materials.

Extracts .docx / .doc / .pdf, strips form boilerplate, tables, references and
figure captions, segments the remainder into functional sections, and writes
`maintenance/corpus/proposal/<sha12>.md` plus `manifest.json`.

Sub-types cannot be inferred from the file, so they come from a sidecar map:
`--subtypes subtypes.json`, shaped `{"<source filename>": "<sub-type label>"}`.
Files missing from the map get an empty label and a warning.

Usage:
    python scripts/proposal_corpus.py build --source <目录> --subtypes <json>
    python scripts/metrics.py --genre proposal --output maintenance/baselines/proposal.md

Requires python-docx and pymupdf; .doc needs Word via pywin32 (Windows only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = SKILL_ROOT / "maintenance" / "corpus" / "proposal"

JUNK_PATTERNS = [
    r"^\s*$",
    r"^\s*第\s*\d+\s*页\s*$",
    r"^\s*国家自然科学基金申请书\s*$",
    r"^\s*\d{4}\s*版\s*$",
    r"^\s*版本：\d+\s*$",
    r"^\s*NSFC\s*\d{4}\s*$",
    r"请于提交后重新下载PDF的正式稿",
    r"^\s*\d{1,3}\s*$",
    r"^\s*图\s*[\d.\-]*\s",
    r"^\s*表\s*[\d.\-]*\s",
    r"^图[\s\d.\-]*[^\n]{0,40}$",
    r"限\d+字以?内",
    r"^\s*（?包括.{0,60}）?$",
    r"^\s*此部分为重点阐述内容",
    r"并填写下表|建议\d+ ?字",
    r"\|",
    r"^\s*https?://",
    r"^\s*\[\d+\]",
]
JUNK_RE = [re.compile(p) for p in JUNK_PATTERNS]

HEAD_RE = re.compile(
    r"^\s*(?:"
    r"第[一二三四五六七八九十]+部分|"
    r"[一二三四五六七八九十]+[、.．]|"
    r"（[一二三四五六七八九十]+）|"
    r"\d+(?:\.\d+){0,2}\s*[、.．]?\s*|"
    r"（\d+）"
    r")\s*(\S[^\n]{0,40})$"
)

FUNCTION_RULES = [
    ("background", ["立项理由", "研究目的", "选题依据", "研究意义", "项目来源", "研究背景", "必要性", "政策趋势", "立项依据"]),
    ("review", ["研究现状", "国内外", "发展趋势", "发展动态", "现状及趋势", "存在问题", "学术研究现状", "实践现状"]),
    ("objective", ["研究目标", "项目目标", "总体目标", "年度目标", "考核指标"]),
    ("content", ["研究内容", "主要内容", "课题分解", "各课题内容", "计划任务", "实际完成"]),
    ("keyproblem", ["关键科学问题", "关键问题", "科技问题", "关键技术问题", "研究难点", "拟解决"]),
    ("method", ["研究方法", "研究方案", "技术路线", "实施方案", "解决方法", "研究路线", "实施过程"]),
    ("innovation", ["创新点", "特色与创新", "先进性", "主要创新"]),
    ("outcome", ["预期成果", "预期研究结果", "主要成果", "成果一览", "研究结论", "成果应用前景", "呈现形式"]),
    ("feasibility", ["可行性", "研究基础", "工作条件", "工作基础", "研究队伍", "科研条件", "参与单位"]),
    ("schedule", ["进度", "年度研究计划", "研究进度", "年度计划"]),
    ("benefit", ["经济社会效益", "社会效益", "经济效益", "生态效益", "科学技术价值", "推广和应用", "成果意义"]),
]


def classify(heading: str) -> str:
    for function, keys in FUNCTION_RULES:
        if any(key in heading for key in keys):
            return function
    return "other"


def is_junk(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if any(pattern.search(line) for pattern in JUNK_RE):
        return True
    cjk = len(re.findall(r"[一-鿿]", stripped))
    if cjk / max(len(stripped), 1) < 0.35:
        return True
    return bool(re.search(r"\d{11}|@|GB/T|JGJ/T", stripped))


def extract(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        import docx

        document = docx.Document(str(path))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.replace("\n", " ") for cell in row.cells))
        return "\n".join(parts)
    if suffix == ".pdf":
        import fitz

        with fitz.open(str(path)) as document:
            return "\n".join(page.get_text() for page in document)
    if suffix == ".doc":
        import win32com.client as win32

        word = win32.gencache.EnsureDispatch("Word.Application")
        word.Visible = False
        document = word.Documents.Open(str(path), ReadOnly=True)
        try:
            return document.Content.Text
        finally:
            document.Close(False)
            word.Quit()
    raise ValueError(f"Unsupported file type: {path.name}")


def segment(raw: str) -> list[dict]:
    raw = raw.replace("\r", "\n")
    if "\n" not in raw.strip()[:2000]:
        raw = re.sub(r"(?<=[。！？])(?=[一-鿿（(])", "\n", raw)
    sections: list[dict] = []
    current = {"function": "other", "heading": "开篇", "parts": []}
    for line in raw.split("\n"):
        stripped = line.strip()
        match = HEAD_RE.match(stripped)
        bare = (
            3 <= len(stripped) <= 26
            and not re.search(r"[，。；：、（）\d]", stripped)
            and len(re.findall(r"[一-鿿]", stripped)) == len(stripped)
        )
        if (match or bare) and len(stripped) <= 46 and not re.search(r"[。；]", stripped):
            heading = match.group(1).strip() if match else stripped
            function = classify(heading)
            if function != "other" or current["parts"]:
                if current["parts"]:
                    sections.append(current)
                current = {"function": function, "heading": heading, "parts": []}
                continue
        if is_junk(line):
            continue
        compact = re.sub(r"\s+", "", stripped)
        if len(compact) < 12:
            continue
        current["parts"].append(compact)
    if current["parts"]:
        sections.append(current)

    merged: list[dict] = []
    for section in sections:
        text = "\n".join(section["parts"])
        if merged and (len(text) < 120 or section["function"] == "other"):
            if section["function"] in ("other", merged[-1]["function"]):
                merged[-1]["text"] += "\n" + text
                continue
        merged.append({"function": section["function"], "heading": section["heading"], "text": text})
    return [section for section in merged if len(section["text"]) >= 120]


def build(source: Path, out: Path, subtypes: dict[str, str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    items = []
    total = 0
    excluded = []
    for path in sorted(source.iterdir()):
        if path.suffix.lower() not in {".doc", ".docx", ".pdf"}:
            continue
        try:
            raw = extract(path)
        except Exception as error:  # noqa: BLE001 - report and skip, never abort the batch
            excluded.append({"source_file": path.name, "reason": f"提取失败：{error!r}"})
            print(f"SKIP {path.name}: {error!r}")
            continue
        sections = segment(raw)
        clean_chars = len(re.sub(r"\s+", "", "\n".join(s["text"] for s in sections)))
        cjk = len(re.findall(r"[一-鿿]", "\n".join(s["text"] for s in sections)))
        raw_chars = len(re.sub(r"\s+", "", raw))
        retention = clean_chars / raw_chars if raw_chars else 0
        # Healthy extracts keep 50-80% of the raw characters after boilerplate
        # removal. A subset-font PDF decodes to symbols, the line filter drops
        # nearly all of it, and retention collapses well below that band.
        if retention < 0.30:
            excluded.append(
                {
                    "source_file": path.name,
                    "reason": f"清洗后仅保留原文 {retention:.0%}，正文疑为乱码（子集化字体）",
                }
            )
            print(f"SKIP {path.name}: garbled text (retention {retention:.0%})")
            continue
        if clean_chars < 3000:
            excluded.append({"source_file": path.name, "reason": f"清洗后仅 {clean_chars} 字，未达最低篇幅"})
            print(f"SKIP {path.name}: too short ({clean_chars})")
            continue

        body = []
        for section in sections:
            body.append(f"## {section['function']} | {section['heading']}")
            body.append("")
            body.append(section["text"])
            body.append("")
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        text_file = f"{sha[:12]}.md"
        (out / text_file).write_text("\n".join(body), encoding="utf-8")
        total += clean_chars

        functions: dict[str, int] = {}
        for section in sections:
            key = section["function"]
            functions[key] = functions.get(key, 0) + len(re.sub(r"\s+", "", section["text"]))
        subtype = subtypes.get(path.name, "")
        if not subtype:
            print(f"WARN {path.name}: no sub-type in the map")
        items.append(
            {
                "sample_id": path.stem[:60],
                "source_file": path.name,
                "source_path": str(path),
                "sha256": sha,
                "text_file": text_file,
                "subtype": subtype,
                "authorship_status": "user_supplied_reference_set; contribution_share_unverified",
                "clean_text_chars": clean_chars,
                "clean_cjk_chars": cjk,
                "section_count": len(sections),
                "functions": functions,
            }
        )
        print(f"{path.name}: {clean_chars} chars, {len(sections)} sections")

    manifest = {
        "generated_on": date.today().isoformat(),
        "source_directory": str(source),
        "corpus_role": "offline_distribution_and_rule_evidence",
        "prompt_loading": "forbidden; use samples/proposal via genres/proposal.md",
        "paragraph_boundaries": "reliable_for_docx; pdf_samples_reflowed_by_line",
        "excluded_sources": excluded,
        "paper_count": len(items),
        "clean_text_chars": total,
        "items": items,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"TOTAL {total} chars across {len(items)} samples")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the proposal corpus")
    sub = parser.add_subparsers(dest="command", required=True)
    builder = sub.add_parser("build")
    builder.add_argument("--source", type=Path, required=True)
    builder.add_argument("--out", type=Path, default=DEFAULT_OUT)
    builder.add_argument("--subtypes", type=Path, help="JSON map of source filename to sub-type label")
    args = parser.parse_args()

    subtypes = {}
    if args.subtypes:
        subtypes = json.loads(args.subtypes.read_text(encoding="utf-8"))
    build(args.source.resolve(), args.out.resolve(), subtypes)


if __name__ == "__main__":
    main()
