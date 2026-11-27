# 工作流与故障恢复

## 身份与归档

用父条目的八位 Key 定位论文，附件 Key 单独核对。入库只调用 Zotero Local API 的 GET 路由并读取返回的本地文件。检测到多份 PDF 时，CLI 会列出候选 Key，由使用者选择原文。--zotero-url 接受 HTTP 环回地址，个人文库使用 users/0。

手动归档使用 archive，同时提供本地 PDF 和含 zotero_key、pdf_key、title 及可选 doi 的 JSON。来源记录为 manual。作者、发表版本和附件对应关系由提交者核查。先用 examples/make_demo.py 演练。

## 稿件与证据

提交 UTF-8 Markdown 正文。CLI 补齐 Obsidian frontmatter。保持元数据行格式，正文使用下列固定的 H2，段落语言可自由选择。

~~~markdown
## Summary
概括问题、方法和主要证据。

## Research question
说明论文面对的条件与约束。

## Method
说明整体流程，再解释关键输入、输出与模块关系。

## Evidence
介绍已核对的结果及其条件。[[Fulltext/ABCD1234#Page 1]]

## Limitations
说明结果的适用范围和仍待验证的条件。
~~~

个人报告依次使用 Takeaways、Walkthrough、Next steps，也需要 Fulltext 页链接。页号从 PDF 文件第 1 页起算，可能和印刷页码不同。校验器拒绝空白页、别的条目及越界页。归档用缩进文本保留提取结果，标出无文本页。公式、图表和跨栏读取顺序以原 PDF 为准。

## 按状态恢复

| 状态 | 接下来的操作 |
| --- | --- |
| ZOTERO_UNAVAILABLE | 打开 Zotero Desktop 并启用本地 API。 |
| FULLTEXT_DEFERRED | 确认 PDF 在本机、可打开、有文字层。扫描件需要授权 OCR 后再提交。 |
| PDF_SELECTION_REQUIRED | 从返回的候选中确认原文附件，用 --pdf-key 重跑。 |
| NOTE_REQUIRED / REPORT_REQUIRED | 补当前缺失的稿件。 |
| FULLTEXT_REVIEW_REQUIRED | 对照变化的 PDF 与已有归档后再替换。 |
| NOTE_REVIEW_REQUIRED / REPORT_REVIEW_REQUIRED | 审阅现稿和上游新版本后提交，保留已有写作修改。 |
| INVALID_ARTIFACT / INVALID_DRAFT | 检查身份、稿件格式或页引用。 |
| KNOWLEDGE_REVIEW_REQUIRED | 重审跨论文页面或当前精读笔记后登记决定。 |
| READY_TO_FINALIZE / ALREADY_COMPLETE | 可以完成记录 / 当前有效版本已完成。 |
| EVENT_REVIEW_REQUIRED | 归档并检查损坏事件，再恢复有效记录或重新完成。 |
| LOCKED | 同一条目有其他写入者。进程异常退出时核实锁内 PID，确认无写入者再处理遗留锁。 |

status 能读取时返回 0，状态字段可能要求后续操作。命令执行错误返回 2。finish 仅在完成记录有效时返回 0。

替换前先用 status 看 sha256，并用 changes 检查此前的人工编辑。编辑器避免同时写同一个目标。CLI 用条目锁序列化自身写入。

~~~text
scholarvault record --vault PATH --key ABCD1234 --kind report --draft candidate.md --replace REVIEWED_SHA256
~~~

替换前保存旧内容到 .scholarvault/revisions/。创建和替换采用同目录临时文件。创建依赖本地文件系统支持硬链接，例如 NTFS、APFS 和 ext4，建议初次试用选本地目录。

## 知识页与写作修改

如果当前论文对跨论文知识没有新增材料，可用 decide --decision no-change --reason "..." 记录理由。如果适合更新，先核对证据再编辑 Knowledge/ 页面并加入对应 [[Notes/ABCD1234]]。使用 decide --decision updated --page Knowledge/Topic.md --reason "..." 登记更新。知识页变化后应重审决定。

changes 对比正文与生成基线。它只读，重复调用不会写第二条审阅记录。Codex 可以读差异，采纳明确的写作修改。涉及新结论时仍应回到原文检验。

## 旧 Vault 迁移

在独立目录初始化，先用合成样例演练。旧 ResearchVault 的目录、模板与属性由其部署管理。ScholarVault 首版使用固定 KEY 文件名和新布局。迁移时，逐篇导入本地原 PDF，将旧笔记整理为本页的正文标题及页链接，然后使用 record 验证。旧格式文档可以并行使用。
