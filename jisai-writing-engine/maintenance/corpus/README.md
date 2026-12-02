# 个人完整语料目录（`maintenance/corpus/`）

本目录用于存放你本人的完整历史文章清洗稿，**永不直接加载进写作 Prompt**，只供 `scripts/scan.py`、`scripts/layers.py` 和 `scripts/metrics.py` 离线统计分布与校准阈值。

- **开源初始状态为空**：此时脚本会自动回退到 `scripts/default_baselines.json` 中的默认数值基线，开箱即用。
- **导入个人文章后自动切换**：运行以下命令之一即可生成 `maintenance/corpus/<genre>/manifest.json`：
  - 通用 Markdown / TXT：`python scripts/import_corpus.py --genre paper --source <你的文章目录>`
  - 学术论文 PDF：`python scripts/paper_corpus.py build --source <你的PDF目录>`
  - 课题 Word / PDF：`python scripts/proposal_corpus.py build --source <你的文件目录>`

个人文章由 `.gitignore` 排除。
