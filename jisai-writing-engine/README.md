# 中文写作风格引擎

**让 AI 把论文、申报书和技术报告从头写到尾，仍然像你。**

单独润色一段，AI 往往写得挺顺。到了整篇报告，容易变成每章用同一种开头，段落各说各话，写到后半篇又换了口气。这个 Skill 从读者和提纲开始管，写到哪一节就读哪一节的样本，交稿前再用脚本找出偏离的地方。你亲手改过的定稿，也能留给下一篇参考。

```bash
npx skills add giszzt/jisai-writing-engine --skill jisai-writing-engine
```

![替自己的声音刻一套铅字。钢笔、书册和铅字组成的封面插图](docs/assets/writing-engine-cover.png)

## 看看它会怎么改稿

一份产线质检申报书，需要在「研究内容」里说清楚要做哪些工作。这里是一组内置的改稿示例。

> **初稿**　全面提升产线质检智能化水平
>
> **改后**　研究多模态质检信息提取与自动标签分类技术，构建缺陷数据标签体系

「提升水平」可以放在研究目标里。评审扫到研究内容，关心的是你准备做什么、能交付什么。改完，标题就交代了要研究的技术和要建成的体系。这类取舍会记在样本里，下次遇到同类小节可以就近参考。[更多课题改稿对照](samples/proposal/revisions.md)

## 一篇长稿是怎么写出来的

1. **先想读者会怎么看。** 审稿人要核对方法和证据，课题评审往往拿着任务和指标来回对照。同一批材料，写成论文或申报书时，章节各自要回答的问题会变。新稿先过提纲检查，确认后再展开。
2. **写到哪一节，就读哪一节的样本。** 写摘要时看原文如何压缩方法和结论，写长小节时看完整小节的段落怎样接起来。样本库同时放典型段落、完整小节和改前改后，正好对应这三种需要。
3. **检查具体偏在哪。** 完稿后脚本查标题、句长、用词密度和段落衔接，把命中的位置标出来。论文和课题材料各有默认统计基线。导入本人语料后，相关检查会优先用你的文章计算参照。论证是否站得住、某句是否该保留，仍要放回上下文审读。

<p align="center">
  <img src="docs/assets/section-samples.png" width="580" alt="左侧是一摞书，右侧是一盏台灯照亮眼前的样本。写到哪一段，就读取相应文体与段落的参考。">
</p>

## 安装后就能试

内置 [论文](genres/paper.md) 和 [课题研究](genres/proposal.md) 文体卡。课题研究覆盖申报、开题、结题与委托研究报告。工作方案、技术规范等可以走通用流程，沿用你手头的目录、字段与术语。

### 你可以直接这样说

- 「用 `jisai-writing-engine` 把这些实验记录整理成论文提纲。逐节说清需要哪条结果支撑，先给我看提纲。」
- 「这段申报书只写了要达到什么目标。保留验收指标，帮我把研究方法和交付物写具体。」
- 「润色这份测评大纲。字段、指标、单位和阈值按原文保留。」
- 「这是我改完的定稿。和你给的初稿做对比学习，看看我哪些改法值得留给下一篇。」

## 让它学会你的写法

先挑几篇自己写得满意的代表作。**完整文章用来算统计参照，选出来的段落和小节用来示范写法。** 可以请 Agent 从代表作里找一段写得紧凑的摘要、一节推得顺的论证，再整理成 [论文样本](samples/paper/README.md) 或 [课题样本](samples/proposal/README.md)。

接下来，把你亲手改过的定稿和 AI 初稿放在一起，说「对比学习」。顺手改的一句可以跳过，有复用价值的先留进改稿对照。同一个习惯在多篇独立稿件里反复出现，再由你决定要不要写进文体卡。[个人语料与改稿学习指南](maintenance/guide.md)

<details>
<summary>环境、命令与常见问题（Troubleshooting）</summary>

- [ ] 用 `node --version` 和 `npx --version` 确认安装工具可用。
- [ ] Agent 需支持 Agent Skills 并能执行 Python。核心脚本需要 Python 3.10+，用 `python --version` 检查。
- [ ] 如需验证安装，进入 Skill 目录运行 `python scripts/verify_skill.py`。通过时显示 `ALL CHECKS PASSED!`。

在 Skill 目录执行以下命令。把示例路径换成自己的文件或目录。

```bash
python scripts/import_corpus.py --genre paper --source my-papers
python scripts/check_outline.py outline.md --genre paper
python scripts/scan.py draft.md --genre paper
python scripts/seams.py draft.md --genre paper
```

| 遇到的问题 | 处理方法 |
| --- | --- |
| Agent 找不到技能 | 用 `npx skills add giszzt/jisai-writing-engine --list` 检查可安装名称，为当前 Agent 安装后开新会话。 |
| 导入后仍用默认基线 | 检查导入与扫描是否在同一 Skill 副本，并使用相同文体代码。 |
| PDF 或 Word 提取不到正文 | 论文 PDF 导入依赖 `pypdf`，课题 PDF 依赖 `pymupdf`，DOCX 依赖 `python-docx`。旧版 DOC 读取需要 Windows、Microsoft Word 和 `pywin32`。扫描件先做 OCR。 |

语料和精选样本分别写到本地 `maintenance/corpus/` 和 `samples/`。重复导入前请备份，想保留已有语料文件可加 `--keep-existing`。对比学习记录默认存入用户目录下的 `.jisai-writing-engine-data/logs/`，可用 `WRITING_ENGINE_DATA_DIR` 或 `SKILL_LOG_DIR` 调整。脚本在本地执行，提交给 Agent 的材料按所用模型服务的方式处理。

维护者可以用 `jisai-meta-skill` 的 `validate_skill.py` 校验包结构。

</details>

<!-- jisai-profile:start -->
## 关于极思狂想

- 微信公众号：极思狂想（ID `Jisairo`）
- [GitHub](https://github.com/giszzt)

<!-- jisai-profile:end -->

## 许可证

[MIT](LICENSE)。安装使用 [Vercel Skills CLI](https://github.com/vercel-labs/skills)。
