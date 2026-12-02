# 变更记录（`changelog.md`）

> 记录 `jisai-writing-engine` 的版本演化与规则变更。写作任务不读本文件。

## v1.0.1

- 简化示例、默认基线和定制文档的说明文字。

## v1.0.0（开源初始版）

- 基于三阶段门控架构正式发布开源版 `jisai-writing-engine`：
  - 内置跨文体写作宪法 `writing-principles.md` 与 7 条语义底线 `anti-patterns.md`
  - 内置两套正式文体增量卡：`genres/paper.md`（学术论文）与 `genres/proposal.md`（课题研究），并支持 `general`（未建档正式文稿）推演模式
  - 脚本支持双模式基线：`scripts/default_baselines.json` 提供默认数值基线（开箱即用）；导入个人语料后自动切换为个人语料现算基线
  - 提供 `scripts/import_corpus.py` 通用语料导入工具、`samples/` 建库规范与合成范例，以及 `scripts/verify_skill.py` 自检脚本
