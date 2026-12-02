# 中文写作风格引擎 · Jisai Writing Engine

写论文、课题材料和技术文稿时，先把结构和证据摆清楚，再把稿子改得像你自己写的。安装后可直接使用内置文体卡和合成范例，也可以用自己的文章与改稿逐步校准。

## 安装

```bash
npx skills add giszzt/jisai-writing-engine --skill jisai-writing-engine
```

- [ ] 安装步骤需要 Node.js 和 npx。用 `node --version`、`npx --version` 检查。
- [ ] 扫描、提纲检查和 Markdown/TXT 语料导入需要 Python 3.10+。用 `python --version` 检查。核心脚本使用 Python 标准库。
- [ ] Agent 需要支持 Agent Skills，并能读写工作区和执行 Python。装好后，进入 skill 目录运行 `python scripts/verify_skill.py`，成功时会输出 `ALL CHECKS PASSED!`。

## 你可以直接这样说

- “按我给的实验记录做一份论文提纲。每节写清楚需要哪些结果支撑，提纲确认后再写正文。”
- “改一下这段申报书的研究内容。保留三项任务和验收指标，把每项用什么方法、交付什么写清楚。”
- “润色这份技术测评大纲。字段、指标原名、单位和阈值都保持原样。”
- “把这几篇我写的论文加入个人语料库。下次写摘要时，参考我交代方法和实验结果的方式。”
- “这是我改完的定稿。和你上次给的原稿做对比学习，列出值得复用的改法。”

## 从提纲到交稿

| 阶段 | 你会拿到什么 |
| --- | --- |
| 定提纲 | 明确读者、核心结论和锁定术语。新写正式文稿时，先查标题树和结构，再提交提纲供你确认。 |
| 写正文 | 写到具体章节时，参照对应文体的段落样本。长文工作区保存写作约定、提纲和分版草稿。 |
| 改稿与交付 | 终稿和扫描前后对比。脚本标出公式化句式、语域偏移和段落衔接问题，其中部分命中会给出改写示例。Agent 结合证据与上下文判断改法。 |

内置[学术论文文体卡](genres/paper.md)和[课题研究文体卡](genres/proposal.md)。后者覆盖申报书、任务书、阶段报告、结题和委托研究报告。工作方案、技术规范、评审答复等可以走通用正式文稿流程，按实际用途确定结构并保留固定字段。

例如，把标题里的“赋能”落到具体工作上，“数据治理赋能智能运维”可按实际内容改为“设备台账与巡检记录的关联方法”。扫描结果记的是可定位的问题，定稿时仍需核对技术事实、引文和数据。

也可以在 skill 目录独立运行检查，将示例文件名换成你的 Markdown 文件。

```bash
python scripts/check_outline.py outline.md --genre paper
python scripts/scan.py draft.md --genre paper
python scripts/seams.py draft.md --genre paper
```

## 调成自己的写法

1. **导入本人原文。** 在 skill 目录运行下方命令，把 `my-papers` 换成存放本人 Markdown 或 TXT 论文的目录。对应文体的扫描会优先用个人语料计算基线。重复导入时，使用 `--keep-existing` 保留之前导入的不同文件。
2. **挑章节样本。** 请 Agent 从代表作里选出摘要、概念界定、实证分析等段落，按[论文样本说明](samples/paper/README.md)或[课题样本说明](samples/proposal/README.md)补入本地样本库。统计基线校准频率，段落样本示范写法。
3. **用定稿积累偏好。** 把你亲手改过的定稿发回，并说“对比学习”。常见改法会作为对照样本沉淀。文体规则的更新需要多篇独立证据和你的确认。详见[定制指南](maintenance/guide.md)。

```bash
python scripts/import_corpus.py --genre paper --source my-papers
```

可选的文件导入器按格式安装依赖。论文 PDF 使用 `pypdf`，课题 PDF 使用 `pymupdf`，课题 DOCX 使用 `python-docx`。旧版 DOC 读取需要 Windows、Microsoft Word 和 `pywin32`。

## 本地数据与配置

个人语料写入 `maintenance/corpus/`，你挑选的原文段落或改稿对照可能写入 `samples/`。建议在单独的本地副本积累这些材料，升级前备份。对比学习记录默认保存在用户目录下的 `.jisai-writing-engine-data/`，可用 `WRITING_ENGINE_DATA_DIR` 改数据目录，或用 `SKILL_LOG_DIR` 改日志目录。Python 检查与导入在本地读写文件。你交给 Agent 的材料如何处理，取决于所用的 Agent 与模型服务。

## 常见问题（Troubleshooting）

| 遇到的问题 | 处理办法 |
| --- | --- |
| 安装后 Agent 没有找到技能 | 运行 `npx skills add giszzt/jisai-writing-engine --list` 检查可安装名称，再选择当前 Agent 安装并开启新会话。 |
| 扫描仍显示默认基线 | 检查文章是否导入了当前 Agent 使用的那个 skill 副本，并确认导入和扫描使用相同的文体代码。 |
| PDF 或 Word 读不到正文 | 确认对应依赖已安装。扫描件先经 OCR 转为可选中文的 PDF 或 UTF-8 文本，再导入。 |
| 有些扫描命中应该保留 | 给 Agent 原始上下文和保留理由，请它在交付时注明。提纲中的固定专名可用 `--locked` 指定。 |

使用旧版 `writing-style` 的读者，可以安装新版并按上面的步骤重新导入本人原文、整理代表段落。先备份旧版的个人样本和素材。

维护者可用 `jisai-meta-skill` 提供的 `validate_skill.py` 做发布包检查。安装后的功能自检使用本仓库的 `scripts/verify_skill.py`。

<!-- jisai-profile:start -->
## 关于极思狂想

- 微信公众号: 极思狂想（ID: Jisairo）
- GitHub: https://github.com/giszzt

<!-- jisai-profile:end -->

## 许可证

[MIT](LICENSE)。安装工具由 [Vercel Skills CLI](https://github.com/vercel-labs/skills) 提供。
