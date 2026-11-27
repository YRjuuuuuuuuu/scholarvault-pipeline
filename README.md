# ScholarVault Pipeline

**把指定 Zotero 论文整理为有证据出处的 Obsidian 笔记。** ScholarVault Pipeline 提供 Python 命令行和 Codex Skill，支持逐篇归档、精读、个人学习报告，以及跨论文知识库更新决策。

命令行处理身份、PDF 文本提取、页引用校验和增量恢复。Codex Skill 指导阅读原文和写作，也可以手动准备 Markdown 正文后提交验证。运行无需云端 API 或 Obsidian 插件。

~~~mermaid
flowchart LR
    A["Zotero 父条目与原 PDF"] --> B["按页归档"]
    B --> C["精读笔记"]
    C --> D["个人学习报告 · 可配置"]
    D --> E["知识库决定"]
    E --> F["验证与完成记录"]
    C -.-> G["生成基线与用户修改差异"]
    D -.-> G
~~~

## 快速体验

需要 Python 3.10 或以上版本。以下命令在仓库目录执行，使用脚本生成的合成论文。可以在 PowerShell、macOS 或 Linux 上运行。

~~~text
python -m pip install .
python examples/make_demo.py ./demo-input
scholarvault init --vault ./demo-vault
scholarvault archive --vault ./demo-vault --paper ./demo-input/paper.json --pdf ./demo-input/example.pdf
scholarvault status --vault ./demo-vault --key DEMO0001
scholarvault record --vault ./demo-vault --key DEMO0001 --kind note --draft ./demo-input/note.md
scholarvault record --vault ./demo-vault --key DEMO0001 --kind report --draft ./demo-input/report.md
scholarvault decide --vault ./demo-vault --key DEMO0001 --decision no-change --reason "Synthetic example"
scholarvault finish --vault ./demo-vault --key DEMO0001
scholarvault finish --vault ./demo-vault --key DEMO0001
~~~

第一次 finish 返回 COMPLETE，第二次返回 ALREADY_COMPLETE。可以在 Obsidian 打开 demo-vault，点击笔记里的证据链接跳到全文页。

## Zotero 与 Codex

1. 在 Zotero Desktop 的设置 → 高级开启本地 API，并确认原始 PDF 已下载到本机。
2. 把 [scholarvault-ingest Skill](skills/scholarvault-ingest/SKILL.md) 的整个目录复制到目标项目的 .agents/skills/ 中。
3. 执行 scholarvault init --vault PATH。首次初始化时可以用 --no-report 关闭个人学习报告要求。
4. 在 Codex 中给出父条目 Key 和 Vault 路径，例如“用 $scholarvault-ingest 把父条目 ABCD1234 入库。先查状态，再补缺失步骤。”多个 PDF 时提供原始附件 Key。

也可以直接调用 scholarvault ingest --vault PATH --key KEY。已有相同 PDF 的归档会复用。精读笔记和报告由写作者准备，使用 [稿件约定](docs/workflow.md) 中的标题和原文页链接提交。

| Vault 路径 | 用途 |
| --- | --- |
| Fulltext/KEY.md | 原 PDF 按页文本与源文件 SHA-256 |
| Notes/KEY.md | 单篇论文精读笔记 |
| Reports/KEY.md | 个人学习报告，绑定全文和精读的来源版本 |
| Knowledge/ | 用户或研究助手维护的跨论文页面 |
| .scholarvault/ | 配置、生成基线、旧稿存档、知识决定和完成记录 |

## 失败恢复

status 只读检查下一阶段，可在 Zotero 关闭时使用。多个附件时 CLI 列候选，等待使用者确定原始 PDF。重复归档、重复提交相同稿件、重复完成操作都会复用已有结果。全文或上游稿件变化时，保留已有稿件并报告需要复核的阶段。经审阅的替换需要提供当前 SHA-256，旧稿会存档。changes 输出正文相对生成基线的差异。详见 [状态与恢复命令](docs/workflow.md)。

## 首版范围

首版面向一个 Vault 对应一个 Zotero 本地个人文库，以及可提取文本的 PDF。OCR、PDF 翻译、外部文献检索和组会汇报使用独立工具。校验器检查页链接、身份和版本，论文主张仍需人工或阅读助手回原文核验。跨栏、公式和图表以原 PDF 为准。旧版 Vault 请先在独立目录试用，按 [迁移说明](docs/workflow.md) 逐篇整理。运行数据可能包含论文内容和元数据，分享时提供合成样例即可。

## 开发与许可

~~~text
python -m pip install .
python -m unittest discover -s tests -v
~~~

测试使用程序生成的 PDF 和环回 Zotero API 模拟服务。仓库提供 Windows 和 Linux 的 GitHub Actions 模板。需要启用 CI 时，将 [测试模板](examples/github-actions-tests.yml) 复制到 .github/workflows/tests.yml。欢迎提供带最小合成复现的 Issue 或 PR。[贡献指南](CONTRIBUTING.md)

使用 [MIT 许可证](LICENSE)。项目受到 [Zotero Analytical Workflow Skills](https://github.com/cheneternity/Zotero-Analytical-Workflow-Skills) 启发。公开版代码、说明和模板为独立实现，使用 [Zotero Local API](https://www.zotero.org/support/dev/web_api/v3/local_api) 和 [pypdf](https://pypdf.readthedocs.io/)。
