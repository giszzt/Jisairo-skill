#!/usr/bin/env python3
"""Stage 1 提纲与契约门控脚本（发给用户确认前必跑）。

把标题检查（A 与 B、X 的 Y、下级复挂、理论腔、口号标题）、契约位置自指、
提纲数量框架凑数、大章导语槽位与课题条目守恒前移到动笔前的提纲阶段，
从物理流程上拦住不合格标题树，不靠模型事后自觉回忆。

用法：
    python scripts/check_outline.py <contract.md 或大纲.md> --genre paper|proposal|general [--locked "指标1,指标2"]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_hints  # noqa: E402
import scan  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STANDARD_YU = {
    "结论与讨论", "结论与建议", "讨论与结论", "讨论与展望", "结论与展望",
    "背景与必要性", "背景与意义", "研究背景与意义", "现状与缺口", "研究现状与存在问题",
    "进度与组织", "效益与前景", "可行性与基础", "可行性与研究基础", "研究基础与可行性",
    "原则与思路", "任务与建设内容", "架构与流程", "计划与保障", "问题与对策", "问题与建议",
}
SELF_REF_RE = re.compile(r"本章|本节|上一章|下一章|上一节|下一节|第\s*[一二三四五六七八九十\d]+\s*章|\d+\.\d+\s*节|前文|(?<!上)下文")
COUNT_TITLE_RE = re.compile(r"[两二三四五六七八九十]\s*(?:大|类|项|条|层|个|种|方面|方向|维度|路径|阶段|环节|模式|体系)")
TREE_NUM_RE = re.compile(
    r"^(?:[-*+]\s*)?(?:#{1,6}\s+|"
    r"\d+(?:\.\d+)*[\.、．]?\s+|"
    r"[一二三四五六七八九十]+、\s*|"
    r"（[一二三四五六七八九十\d]+）\s*|"
    r"第[一二三四五六七八九十\d]+章\s+)"
)


def parse_heading_level(raw: str) -> tuple[int, str] | None:
    line = raw.rstrip()
    stripped = line.lstrip()
    if not stripped or stripped.startswith(("|", ">", "```")):
        return None
    m_md = re.match(r"^(#{1,6})\s+(.+)", stripped)
    if m_md:
        return len(m_md.group(1)), scan.clean_heading(m_md.group(2))

    indent = len(line) - len(stripped)
    body = re.sub(r"^[-*+]\s+", "", stripped)
    body = re.sub(r"^\*\*([^*]+)\*\*", r"\1", body).strip()
    if re.match(r"^第[一二三四五六七八九十\d]+章\s+", body):
        title = re.sub(r"^第[一二三四五六七八九十\d]+章\s+", "", body)
        return 1, scan.clean_heading(title)
    m_dot = re.match(r"^(\d+(?:\.\d+)*)[\.、．]?\s+(.+)", body)
    if m_dot:
        lvl = m_dot.group(1).count(".") + 1
        return lvl, scan.clean_heading(m_dot.group(2))
    if re.match(r"^[一二三四五六七八九十]+、", body):
        return 1, scan.clean_heading(body)
    if re.match(r"^（[一二三四五六七八九十]+）", body):
        return 2, scan.clean_heading(body)
    if re.match(r"^（\d+）", body):
        return 3, scan.clean_heading(body)
    if stripped.startswith(("-", "*", "+")) and len(scan.compact(body)) <= 32:
        return (indent // 2) + 1, scan.clean_heading(body)
    return None


def extract_outline_headings(text: str) -> list[tuple[int, int, str]]:
    lines = text.splitlines()
    tree_start = None
    tree_lvl = 6
    for i, line in enumerate(lines):
        m = re.match(r"^\s{0,3}(#{1,6})\s+.*标题树", line)
        if m:
            tree_start = i + 1
            tree_lvl = len(m.group(1))
            break
    if tree_start is not None:
        heads = []
        in_code = False
        for i in range(tree_start, len(lines)):
            line = lines[i]
            if line.lstrip().startswith("```"):
                in_code = not in_code
                continue
            m_next = re.match(r"^\s{0,3}(#{1,6})\s+\S", line)
            if not in_code and m_next and len(m_next.group(1)) <= tree_lvl:
                break
            parsed = parse_heading_level(line)
            if parsed and parsed[1]:
                heads.append((i + 1, parsed[0], parsed[1]))
        if heads:
            return heads

    meta_heads = {"契约", "写作契约", "读者", "读者的四个答案", "一句话核心结论", "核心结论", "样本对照表", "特殊要求", "用户的特殊要求", "规划补充项"}
    md_heads = scan.draft_headings(text)
    if len(md_heads) >= 2 and md_heads[0][1] == 1 and sum(1 for h in md_heads if h[1] == 1) == 1:
        md_heads = md_heads[1:]
    filtered = [h for h in md_heads if h[2] not in meta_heads]
    if filtered:
        return filtered

    plain = []
    for i, line in enumerate(lines):
        if TREE_NUM_RE.match(line.lstrip()):
            parsed = parse_heading_level(line)
            if parsed and parsed[1]:
                plain.append((i + 1, parsed[0], parsed[1]))
    return plain


def check_outline(text: str, genre: str, locked: set[str] | None = None) -> tuple[bool, str]:
    locked = {scan.clean_heading(x) for x in (locked or set()) if x.strip()}
    heads = extract_outline_headings(text)
    if not heads:
        return False, "# 提纲门控报告\n\n未在文件中识别出标题树或 Markdown 标题，请先列出完整标题树再跑检查。"

    a_de, a_yu, src_label = scan.heading_baseline_rates()

    topic, other_de, restate, theory, slogan, yu_nonstd, count_titles = [], [], [], [], [], [], []
    yu_all = []
    parents: dict[int, str] = {}
    children_count: dict[tuple[int, str], int] = {}

    for n, level, title in heads:
        is_locked = title in locked or any(lk and lk in title for lk in locked)
        loc = f"- 第 {n} 行：{title}"
        upper_keys = sorted(k for k in parents if k < level)
        if upper_keys:
            p_key = (upper_keys[-1], parents[upper_keys[-1]])
            children_count[p_key] = children_count.get(p_key, 0) + 1

        if not is_locked:
            topics = scan.possessive_de(title)
            if topics and re.search(scan.HEADING_ASPECT, title):
                topic.append(loc)
            elif topics:
                other_de.append(loc)
            if topics and upper_keys and any(len(t) >= 2 and t in parents[upper_keys[-1]] for t in topics):
                restate.append(f"- 第 {n} 行：{parents[upper_keys[-1]]} → {title}")
            if re.search(scan.HEADING_THEORY, title):
                theory.append(loc)
            if (title == "问题的提出" or "作为" in title or title.startswith("与")
                    or (title.startswith("从") and "到" in title and not re.search("[“\"]", title))):
                slogan.append(loc)
            if re.search("[与和及]", title):
                yu_all.append(loc)
                if title not in STANDARD_YU:
                    yu_nonstd.append(loc)
            if COUNT_TITLE_RE.search(title):
                count_titles.append(loc)

        parents = {k: v for k, v in parents.items() if k < level}
        parents[level] = title

    repeats = sorted(t for t in {h[2] for h in heads}
                     if re.search(scan.HEADING_SUMMARY, t) and sum(1 for h in heads if h[2] == t) >= 3)

    yu_over = (
        (len(yu_nonstd) >= 3 and len(yu_nonstd) / len(heads) > 0.15)
        or (len(yu_all) - 2 * a_yu * len(heads) >= 3)
    )

    self_refs = []
    for idx, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("#") or "标题树" in line:
            continue
        if SELF_REF_RE.search(line) and "不写" not in line and "不用" not in line and "禁用" not in line:
            self_refs.append(f"- 第 {idx} 行：{line.strip()[:70]}")

    min_lvl = min(h[1] for h in heads)
    top_counts = [v for (lvl, _), v in children_count.items() if lvl == min_lvl and v >= 2]
    rigid_split = len(top_counts) >= 3 and len(set(top_counts)) == 1

    issues = 0
    out = [
        f"# Stage 1 提纲门控报告（{scan.GENRE_LABELS.get(genre, genre)}）",
        "",
        f"共检测标题 **{len(heads)}** 个（{src_label}，基线含\"与/和/及\"占比 {a_yu:.0%}）。"
        + (f"已豁免锁定专名 {len(locked)} 项。" if locked else ""),
        "",
    ]

    def add_block(title_str: str, hint_key: str | None, custom_hint: str | None, items: list[str]) -> None:
        nonlocal issues
        if not items:
            return
        issues += 1
        out.append(f"## {title_str}（{len(items)} 处）")
        out.append("")
        if hint_key:
            out.extend(rules_hints.format_hint(hint_key))
        elif custom_hint:
            out.append(custom_hint)
        out.append("")
        out.extend(items[:20])
        out.append("")

    add_block("1. 话题加角度标题（必改）", "heading_topic", None, topic)
    add_block("2. 下级标题用\"的\"复挂上级主题词（必改）", "heading_restate", None, restate)
    add_block("3. 理论腔抽象词收尾（必改）", "heading_theory", None, theory)
    add_block("4. 教科书或口号式标题（必改）", "heading_slogan", None, slogan)
    if repeats:
        add_block("5. 每章挂同名小结（必改）", None, "小结只放在需要归纳多项内容的地方，不每章都挂。", [f"- {t}" for t in repeats])
    if other_de and len(other_de) / len(heads) > max(2 * a_de, 0.05):
        add_block(f"6. 其他非修饰性\"的\"偏多（基线占比 {a_de:.0%}）", "heading_topic", None, other_de)
    if yu_over:
        show_yu = yu_nonstd if yu_nonstd else yu_all
        add_block(
            f"7. 自拟标题并列\"与/和/及\"偏多（本稿自拟 {len(yu_nonstd)}/{len(heads)} = {len(yu_nonstd)/len(heads):.0%}，基线全部标题仅 {a_yu:.0%}）",
            "heading_yu",
            None,
            show_yu,
        )
    if len(count_titles) >= 2:
        add_block(
            "8. 标题带数量框架凑数（核查）",
            None,
            "标题直接写出核心对象或动作，少用\"三大\"\"四类\"\"两条\"凑数；确系既有制度专名可留。",
            count_titles,
        )
    if self_refs and genre in {"paper", "proposal"}:
        add_block("9. 契约/规划描述含章节位置自指（必改，防止带入正文）", "chapter_self_ref", None, self_refs[:10])

    notes = []
    if rigid_split:
        notes.append(f"- **结构均匀度提示**：顶层 {len(top_counts)} 个带小节的大章全部拆成恰好 {top_counts[0]} 个小节，请确认每一处拆分都是内容决定的，而非为了视觉对称凑数。")
    if genre == "paper" and top_counts:
        notes.append(f"- **论文大章导语槽位**：本提纲有 {len(top_counts)} 个带小节的大章，请确认契约里已逐章写明章首段职能（结论讨论拆分、首节即铺垫两类除外），且职能描述不含章节号。")
    if genre == "proposal":
        notes.append("- **课题单元守恒**：发给用户确认前，请核对缺口条数、研究内容项数、创新点条数守恒，且关键术语逐字一致。")

    if notes:
        out.append("## 规划结构核对提示")
        out.append("")
        out.extend(notes)
        out.append("")

    passed = issues == 0
    verdict = "**结论：PASS** — 提纲与标题树通过 Stage 1 门控，可发给用户确认。" if passed else f"**结论：FAIL（{issues} 类必改项）** — 请按上述提示修改标题树/契约后重跑本脚本，PASS 后再发用户确认。"
    out.append(verdict)
    return passed, "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1 提纲与标题树硬门控")
    parser.add_argument("outline", type=Path, help="contract.md 或纯提纲 Markdown 文件")
    parser.add_argument("--genre", required=True)
    parser.add_argument("--locked", default="", help="外部锁定的专名或任务书指标原名，逗号分隔")
    args = parser.parse_args()
    locked = {x.strip() for x in re.split(r"[,，;；]", args.locked) if x.strip()}
    passed, report = check_outline(args.outline.read_text(encoding="utf-8"), args.genre, locked=locked)
    print(report)
    sys.exit(0 if passed else 2)


if __name__ == "__main__":
    main()
