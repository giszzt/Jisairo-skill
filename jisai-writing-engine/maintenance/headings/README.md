# 个人标题目录库（`maintenance/headings/`）

本目录用于存放你本人写过的完整论文或报告目录，供 `scripts/check_outline.py` 和 `scripts/scan.py` 现算你的个人标题基线（非修饰性“的”占比与并列“与”占比）。

- **开源初始状态为空**：脚本自动使用 `scripts/default_baselines.json` 中的默认标题基线。
- **添加方式**：新建 `toc-<主题>.md`（如 `toc-project-a.md`），每行写一个带编号的标题，不要写正文：

```markdown
# 某研究报告完整目录（示例格式）
1 引言
2 多模态传感数据底座构建
2.1 异构信号同步采集
2.2 特征对齐与清洗规范
3 结论与讨论
```

添加完成后运行 `python scripts/verify_skill.py`，脚本会自动校验你的真实目录在标题门控中是否零误报。
