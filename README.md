# Jisairo-skill


这里收着一些我自己长期在用、也会继续打磨的 skills。

它们大多从真实工作里长出来：写作风格怎么稳定复用，PPT 备注怎么写得像现场说话，一张已经压平的图片怎样重新变回可编辑文件。每个 skill 都是独立目录，里面放工作流、参考资料和需要的脚本。

## Skills

| Skill | 说明 |
| --- | --- |
| [jisai-writing-engine](./jisai-writing-engine/) | 中文正式文稿写作与润色，内置论文、课题研究文体卡，支持语料导入与改稿对比学习。[独立仓库与版本发布](https://github.com/giszzt/jisai-writing-engine) |
| [ppt-notes-writer](./ppt-notes-writer/) | PPT 演讲者备注生成工具，用于根据幻灯片内容生成适合现场讲述的 speaker notes。 |
| [photo2slide](./photo2slide/) | 将现场拍摄、侧拍或受遮挡的 PPT 照片重建为正面、完整、清晰的标准幻灯片 PNG。 |
| [FigEdit · 图易编](https://github.com/giszzt/figedit) | 把截图、论文配图和流程图重建为可编辑 SVG 与原生 PowerPoint，保留文字、形状、公式和必要的图片资产。已迁移至独立仓库。 |
| [FigEcho · 图易现](https://github.com/giszzt/FigEcho) | 从参考技术图中提炼可迁移的视觉系统，生成完整提示词与同风格新图，并把常用风格保存为可检索的 Style Pack。已迁移至独立仓库。 |

按需取用。仍在本仓库维护的 skill 以 `SKILL.md` 作为 Agent 工作说明，已独立维护的项目从上表进入对应仓库。

### 安装中文写作风格引擎

```bash
npx skills add giszzt/Jisairo-skill --skill jisai-writing-engine
```
