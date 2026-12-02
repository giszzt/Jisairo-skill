#!/usr/bin/env python3
"""通用 Markdown / 纯文本个人语料导入脚本。

将用户本人的历史文章目录（.md / .txt）清洗并导入到 maintenance/corpus/<genre>/，
生成标准 manifest.json。导入完成后，scan.py 和 layers.py 会自动从内置默认基线
切换为基于你本人语料现算的专属基线。

如需直接导入 PDF 论文或 Word/PDF 课题材料，也可分别使用：
  - python scripts/paper_corpus.py build --source <PDF目录>
  - python scripts/proposal_corpus.py build --source <Word/PDF目录>

用法：
    python scripts/import_corpus.py --genre paper --source <你的文章目录>
    python scripts/import_corpus.py --genre proposal --source <你的课题目录>
    python scripts/import_corpus.py --genre <自定义文体代码> --source <你的文章目录>
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SKILL_ROOT = Path(__file__).resolve().parent.parent


def clean_markdown(text: str) -> str:
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(lines).strip()


def build_corpus(genre: str, source_dir: Path, keep_existing: bool = False) -> None:
    if not source_dir.is_dir():
        raise SystemExit(f"源目录不存在：{source_dir}")

    corpus_dir = SKILL_ROOT / "maintenance" / "corpus" / genre
    corpus_dir.mkdir(parents=True, exist_ok=True)

    if not keep_existing:
        for old in corpus_dir.glob("*.md"):
            if old.name.upper() != "README.MD":
                old.unlink()

    files = sorted(
        p for p in source_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".md", ".txt"} and p.name.upper() != "README.MD"
    )
    if not files:
        raise SystemExit(f"在 {source_dir} 下未找到 .md 或 .txt 文件。")

    items = []
    for path in files:
        raw = path.read_text(encoding="utf-8", errors="replace")
        cleaned = clean_markdown(raw)
        cjk_chars = len(re.findall(r"[一-鿿]", cleaned))
        if cjk_chars < 200:
            print(f"跳过（中文字符不足 200）：{path.name}")
            continue
        digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
        text_file = f"{digest[:12]}.md"
        (corpus_dir / text_file).write_text(f"## body | 全文\n\n{cleaned}\n", encoding="utf-8")
        items.append({
            "sample_id": path.stem,
            "source_file": path.name,
            "sha256": digest,
            "text_file": text_file,
            "clean_text_chars": len(re.sub(r"\s", "", cleaned)),
            "cjk_chars": cjk_chars,
        })

    manifest = {
        "generated_on": dt.date.today().isoformat(),
        "genre": genre,
        "corpus_role": "offline_distribution_and_rule_evidence",
        "prompt_loading": "forbidden; use samples/<genre>/ via genres/<genre>.md",
        "paper_count": len(items),
        "clean_text_chars": sum(i["clean_text_chars"] for i in items),
        "items": items,
    }
    (corpus_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已导入 {len(items)} 篇（共 {manifest['clean_text_chars']} 字）-> {corpus_dir}")
    print("后续运行 scripts/scan.py 和 scripts/layers.py 将自动使用你的个人语料基线。")


def main() -> None:
    parser = argparse.ArgumentParser(description="通用个人语料导入脚本（.md / .txt）")
    parser.add_argument("--genre", required=True, help="文体代码，如 paper / proposal / 自定义代码")
    parser.add_argument("--source", type=Path, required=True, help="存放个人原文的目录")
    parser.add_argument("--keep-existing", action="store_true", help="保留目录内已有语料文件")
    args = parser.parse_args()
    build_corpus(args.genre, args.source, keep_existing=args.keep_existing)


if __name__ == "__main__":
    main()
