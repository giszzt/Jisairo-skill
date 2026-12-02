#!/usr/bin/env python3
"""jisai-writing-engine 一键防退化与双模式自检脚本。

每次迭代改完规则或脚本后运行，验证：
  1. 体量与可读性预算（防打补丁臃肿、防出现超长散文墙）
  2. 写作观自检、文件指针完整性与运行时文档纯净度
  3. 双模式基线检查（冷启动默认基线可用；若用户已放入 maintenance/headings/toc-*.md 则自动追加零误报校验）
  4. Stage 1 提纲门控（check_outline.py）精准拦截 A 与 B / X 的 Y / 理论腔 / 位置自指，放行合法与锁定专名提纲
  5. Stage 3 扫描（scan.py）与接缝（seams.py）零误伤规程模板，同时 100% 拦住典型 AI 腔并输出改写范例

用法：
    python scripts/verify_skill.py
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import check_outline  # noqa: E402
import layers  # noqa: E402
import scan  # noqa: E402
import seams  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def run_all() -> int:
    failures: list[str] = []

    # 1. 体量与零散文墙检查
    budgets = {
        "SKILL.md": 3200,
        "writing-principles.md": 4200,
        "anti-patterns.md": 2800,
        "genres/paper.md": 5500,
        "genres/proposal.md": 6500,
    }
    sizes = {}
    print("=== 1. 体量与可读性预算 ===")
    for rel, max_chars in budgets.items():
        txt = (SKILL_ROOT / rel).read_text(encoding="utf-8")
        sz = len(txt)
        sizes[rel] = sz
        body_txt = re.sub(r"\A---\n.*?\n---\n", "", txt, flags=re.S)
        body_txt = re.sub(r"```.*?```", "", body_txt, flags=re.S)
        walls = [len(p.strip()) for p in body_txt.split("\n\n") if len(p.strip()) > 260 and not p.strip().startswith(("|", "```", "-", "1."))]
        status = "OK" if sz <= max_chars else f"OVER({sz}>{max_chars})"
        print(f"  {rel:25s} | {sz:5d} chars (limit {max_chars}) | >260w prose walls={len(walls)} | {status}")
        if sz > max_chars:
            failures.append(f"体量超预算: {rel} = {sz} > {max_chars}")
        if rel in ("SKILL.md", "writing-principles.md", "anti-patterns.md") and walls:
            failures.append(f"规则文件出现超长散文墙: {rel} ({walls})")

    upfront_paper = sizes["SKILL.md"] + sizes["writing-principles.md"] + sizes["genres/paper.md"]
    upfront_prop = sizes["SKILL.md"] + sizes["writing-principles.md"] + sizes["genres/proposal.md"]
    print(f"  启动加载总量（SKILL + 宪法 + 单卡）: paper={upfront_paper} 字, proposal={upfront_prop} 字")

    # 2. 写作观自检 & 引用文件存在性
    print("\n=== 2. 写作观自检与文件完整性 ===")
    wp = (SKILL_ROOT / "writing-principles.md").read_text(encoding="utf-8")
    wp_m = layers.measure(wp, "paper")
    wp_h = "\n".join(scan.heading_check(wp))
    if wp_m["preview_n"] != 0 or wp_m["splice_n"] != 0 or "没有发现。" not in wp_h:
        failures.append(f"写作观自检异常: preview={wp_m['preview_n']}, splice={wp_m['splice_n']}")
    else:
        print("  writing-principles.md 自检 PASS (preview=0, splice=0, heading=没有发现)")

    required_files = [
        "writing-principles.md", "anti-patterns.md",
        "genres/paper.md", "genres/proposal.md",
        "scripts/default_baselines.json",
        "scripts/check_outline.py", "scripts/scan.py", "scripts/seams.py",
        "scripts/layers.py", "scripts/rules_hints.py", "scripts/improve.py",
        "scripts/observe.py", "scripts/import_corpus.py",
    ]
    missing = [f for f in required_files if not (SKILL_ROOT / f).exists()]
    if missing:
        failures.append(f"核心文件缺失: {missing}")
    else:
        print(f"  核心文件完整性 PASS ({len(required_files)} 个核心文件齐全)")

    # 2b. 运行时文档不得混入语料统计/样本数/证据比值等过程性维护说明
    leak_pat = re.compile(r"(?:\d+\s*篇|\d+\s*份|\d+\s*万字|\b\d+/\d+\b|9\s*个大章|仅出现\s*1\s*次)")
    leaks = []
    for rel in budgets:
        txt = (SKILL_ROOT / rel).read_text(encoding="utf-8")
        for idx, line in enumerate(txt.splitlines(), 1):
            if leak_pat.search(line):
                leaks.append(f"{rel}:{idx} -> {line.strip()[:60]}")
    if leaks:
        failures.append(f"运行时文档混入样本统计/过程说明: {leaks}")
    else:
        print("  运行时文档纯净度 PASS（0 处样本数/语料统计等过程性文字混入）")

    # 3. 个人目录零误报校验（如用户已导入 maintenance/headings/toc-*.md）
    print("\n=== 3. 标题基线与用户目录校验 ===")
    a_de, a_yu, src_label = scan.heading_baseline_rates()
    print(f"  当前标题基线来源: {src_label} (a_de={a_de:.2%}, a_yu={a_yu:.2%})")
    toc_files = sorted((SKILL_ROOT / "maintenance" / "headings").glob("toc-*.md"))
    if toc_files:
        for tf in toc_files:
            raw_lines = [l.strip() for l in tf.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
            md_toc = "## 标题树\n\n" + "\n".join(raw_lines)
            passed, rep = check_outline.check_outline(md_toc, "proposal")
            if not passed:
                failures.append(f"用户真实目录被误报: {tf.name}\n{rep[:400]}")
            else:
                print(f"  {tf.name} ({len(raw_lines)} 标题): PASS")
    else:
        print("  尚未导入个人目录（冷启动默认基线模式）：跳过个人 TOC 回归")

    # 4. Stage 1 提纲硬卡点正反测试
    print("\n=== 4. Stage 1 提纲门控（check_outline.py）正反测试 ===")
    bad_paper_outline = """# 写作契约
## 标题树
- 1 引言
- 2 预测性维护的概念演进与理论逻辑
  - 2.1 维护的内涵与机理
  - 2.2 维护体系的构建与评估
- 3 多源数据融合与特征提取与分类
  - 3.1 问题的提出
  - 3.2 从静态阈值到动态预警

## 章节规划
第 2 章为第 3 章的算法设计提供理论基础。
"""
    ok_bad, rep_bad = check_outline.check_outline(bad_paper_outline, "paper")
    if ok_bad or "话题加角度" not in rep_bad or "理论腔" not in rep_bad or "位置自指" not in rep_bad:
        failures.append("Stage 1 未能拦住不合格论文提纲")
    else:
        print("  不合格论文提纲拦截 PASS（精准命中话题加角度 / 理论腔 / 位置自指）")

    good_outline = """# 写作契约
## 标题树
# 基于多模态传感融合的工业装备故障诊断方法
## 1 引言
## 2 工业装备多模态故障诊断逻辑框架
### 2.1 异构传感数据底座构建
### 2.2 跨模态特征对齐方法
## 3 面向典型产线场景的实验验证
### 3.1 轴承早期微弱故障识别
### 3.2 跨工况迁移诊断效果评估
## 4 结论与讨论
"""
    ok_good, rep_good = check_outline.check_outline(good_outline, "paper")
    if not ok_good:
        failures.append(f"合法论文提纲被误拦:\n{rep_good}")
    else:
        print("  合法论文提纲放行 PASS")

    locked_outline = """# 写作契约
## 标题树
## 1 考核指标：多源数据的采集与演进机理
## 2 系统总体架构设计
"""
    ok_locked, rep_locked = check_outline.check_outline(locked_outline, "proposal", locked={"考核指标：多源数据的采集与演进机理"})
    if not ok_locked:
        failures.append(f"锁定专名豁免失效:\n{rep_locked}")
    else:
        print("  外部锁定专名豁免 PASS")

    # 5. Stage 3 扫描与接缝测试（冷启动默认基线模式）
    print("\n=== 5. Stage 3 扫描（scan.py）与接缝（seams.py）正反测试 ===")
    bad_draft = """# 工业预测性维护方法研究

## 1 引言

随着人工智能技术的飞速发展，工业预测性维护取得了令人振奋的里程碑式进展。值得注意的是，这并不是简单的算法升级，而是底层逻辑的范式颠覆。

核心问题：如何实现低成本部署。本章将从以下几个方面展开阐述。

## 2 技术路线

我们把数据放进模型里。系统可以自动识别故障。任何设备本身都只是物理载体，不再需要人工巡检。这彰显了团队的技术实力，未来可期！
"""
    rep_scan = scan.scan(bad_draft, "paper")
    must_hit = ["宣传式拔高", "空洞大词", "章节位置自指", "冒号后面只接一句话", "否定对比"]
    missed = [m for m in must_hit if m not in rep_scan]
    if missed:
        failures.append(f"Stage 3 扫描漏报典型 AI 腔: {missed}")
    else:
        print(f"  典型 AI 腔精准拦截 PASS（命中全部 {len(must_hit)} 类测试项并输出改法）")

    spec_doc = """# 工业视觉质检系统测评大纲

## 1 测评项清单

1. **适用范围**：面向半导体晶圆表面缺陷在线视觉检测设备。
2. **输入参数**：高分辨率线阵相机采集的 16-bit 灰度图像序列（分辨率 ≥ 4096×4096）。
3. **输出指标**：单帧推理时延 ≤ 20 ms，微小划痕漏检率 ≤ 0.2%。
4. **判定依据**：依据 GB/T 39116-2020 执行分级核验。
"""
    rep_gen = scan.scan(spec_doc, "general")
    if "冒号后面只接一句话" in rep_gen:
        failures.append("general 模式下误伤了规程固定字段冒号")
    else:
        print("  general 模式规程固定字段零误伤 PASS")

    rep_seams = seams.seam_table(bad_draft, "paper")
    if "接缝" not in rep_seams:
        failures.append("seams.py 报告生成异常")
    else:
        print("  seams.py 接缝分析运行 PASS")

    print("\n" + ("=" * 48))
    if failures:
        print(f"VERIFY FAILED ({len(failures)} 项失败):")
        for f in failures:
            print("  -", f)
        return 1
    print("ALL CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.exit(run_all())
