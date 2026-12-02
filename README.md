<div align="center">

# ScholarVault Pipeline

**Evidence-Linked AI Agent + Zotero + Obsidian Research Workflow**

把指定 Zotero 论文转化为**可溯源、带原论文图表、可持续学习个人写作风格**的 Obsidian 精读笔记与组会汇报工作流。<br/>
原生适配 **Antigravity / OpenAI Codex / Claude Code** 及任意支持 Skill 或 CLI 的 AI 编码助手。

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f)](LICENSE)
[![Agents](https://img.shields.io/badge/AI%20Agents-Antigravity%20%7C%20Codex%20%7C%20Claude%20Code-6f42c1)](skills/scholarvault-ingest/SKILL.md)
[![Zotero Local API](https://img.shields.io/badge/Zotero-Local%20API%20v3-CC2936)](docs/workflow.md)
[![Obsidian](https://img.shields.io/badge/Obsidian-Markdown%20Vault-7C3AED)](docs/workflow.md)

</div>

---

## 为什么做 ScholarVault Pipeline v2？

在用 AI 辅助读论文和写 Obsidian 笔记时，常见做法往往会踩中四个坑：**笔记沦为死板的八股文填空表**、**在 Obsidian 里把全文/PDF 重复存一遍导致侧边栏臃肿**、**纯文字摘要丢掉了最关键的架构图与实验曲线**、以及**每次重写依然满嘴 AI 腔**。

**ScholarVault Pipeline v2** 采用 **“确定性 Python 状态机 CLI + 跨 Agent 标准化 Skill”** 架构：CLI 负责本地只读 Zotero 对接、SHA-256 证据校验、PyMuPDF 图表裁切与断点恢复；AI Agent 专注深度阅读、直觉拆解、跨论文综合与风格自学习。全程本地运行，无需额外云端 API 或 Obsidian 第三方插件。

| 核心痛点 | 传统脚本 / v1 模板方案 | **ScholarVault Pipeline v2** |
| :--- | :--- | :--- |
| **笔记可读性** | 固定死板标题，强行拆分 `Notes/` 与 `Reports/` | **单篇融合主笔记**（自由标题层级 + 直觉算例 + 公式符号 + 思考题），按 `Notes/<课题>/` 分类 |
| **阅读与存储边界** | 在 Obsidian 侧边栏堆积大量 `Fulltext/` 原始文本 | **Zotero 专注原文阅读，Obsidian 专注知识沉淀**；全文隐藏缓存至 `.scholarvault/fulltext/`，笔记用 `zotero://` 直链跳页 |
| **原论文图表** | 仅有文字复述，缺少架构图与实验图 | 内置 **`extract-visuals`**（PyMuPDF）精准裁切论文原图至 `_assets/<KEY>/` 并校验图片引用存在性 |
| **写作风格演进** | 每次输出都是通用 AI 腔，改完下次照旧 | 内置 **`learn` 差异扫描 + 三层风格记忆**（`anti-patterns` / `gold-anchors` / `exemplars`），越用越像你本人 |
| **文献入库控制** | 自动抓取全塞进文库，噪音大 | Skill 强制 **Stage 0 检索筛选门控**（先出清单由人圈选，再授权入库） |

---

## 端到端架构与工作流闭环

```mermaid
flowchart LR
    S0["Stage 0 · 文献检索门控<br/>AI 检索排序 → 人工圈选"] --> Z["Zotero Desktop<br/>原文管理 · 精读 · 翻译"]
    Z -->|"Local API (只读 GET)"| I["scholarvault ingest<br/>智能识别原版 PDF"]
    I --> FT[".scholarvault/fulltext/<br/>隐藏按页文本 + SHA-256"]
    I --> VIS["scholarvault extract-visuals<br/>PyMuPDF 原图裁切 → _assets/"]
    SM[".scholarvault/style-memory/<br/>反模式 · 金样锚点 · 修改范例"] --> AG["AI Agent 精读与写作<br/>(Antigravity / Codex / Claude Code)"]
    FT --> AG
    VIS --> AG
    AG -->|"scholarvault record"| OB["Obsidian Vault<br/>Notes/&lt;Topic&gt;/ · Knowledge/ · 汇报"]
    OB -->|"人工修订 → scholarvault learn"| SM
    OB -->|"decide + finish"| EV[".scholarvault/events/<br/>幂等完成校验记录"]
```

---

## 30 秒离线快速体验（无需启动 Zotero）

要求 **Python 3.10+**，支持 Windows PowerShell、macOS 与 Linux：

```bash
# 1. 安装核心包（如需原图裁切功能，安装 visuals 扩展）
python -m pip install .
# 可选：启用 PyMuPDF 图表提取
python -m pip install ".[visuals]"

# 2. 生成离线合成样例论文与 v2 笔记草稿
python examples/make_demo.py ./demo-input --v2

# 3. 初始化 v2 模式 Vault（隐藏全文层 + 自由标题 + 课题子目录）
scholarvault init --vault ./demo-vault --v2

# 4. 离线归档 → 查状态 → 校验写入笔记 → 记录知识库决策 → 完结校验
scholarvault archive --vault ./demo-vault --paper ./demo-input/paper.json --pdf ./demo-input/example.pdf
scholarvault status --vault ./demo-vault --key DEMO0001
scholarvault record --vault ./demo-vault --key DEMO0001 --kind note --topic Systems --slug "2024 - Cache Study (DEMO0001)" --draft ./demo-input/note_v2.md
scholarvault decide --vault ./demo-vault --key DEMO0001 --decision no-change --reason "Synthetic demo"
scholarvault finish --vault ./demo-vault --key DEMO0001
scholarvault finish --vault ./demo-vault --key DEMO0001
```

首次 `finish` 返回 `COMPLETE`，再次执行幂等返回 `ALREADY_COMPLETE`。直接用 Obsidian 打开 `./demo-vault`，即可看到干净无 `Fulltext/` 冗余的 `Notes/Systems/2024 - Cache Study (DEMO0001).md`。

---

## 接入你的 AI Agent（Antigravity / Codex / Claude Code）

### 第一步：准备本地环境

1. **开启 Zotero 本地 API**：打开 Zotero Desktop → **设置 → 高级** → 勾选 **“允许此计算机上的其他应用程序与 Zotero 通信”**（默认监听 `http://127.0.0.1:23119`）。
2. **安装命令行工具**：
   ```bash
   git clone https://github.com/YRjuuuuuuuuu/scholarvault-pipeline.git
   cd scholarvault-pipeline
   python -m pip install -e ".[visuals]"
   ```
3. **初始化你的 Obsidian Vault**：
   ```bash
   scholarvault init --vault /path/to/ScholarVault --v2
   ```

### 第二步：挂载 Skill 与工作区规范

将仓库中的 [`skills/scholarvault-ingest/`](skills/scholarvault-ingest/) 整个目录复制到你的研究工作区对应位置，并按需参考 [`AGENTS.md.example`](skills/scholarvault-ingest/templates/AGENTS.md.example) 配置工作区规则：

| AI Agent | Skill 放置路径 | 触发方式示例 |
| :--- | :--- | :--- |
| **Antigravity** | `<workspace>/.agents/skills/scholarvault-ingest/` | 直接在对话中提出文献检索、论文入库或组会汇报需求（自动发现技能） |
| **OpenAI Codex** | `<workspace>/.agents/skills/scholarvault-ingest/` | 在提示词中调用 `$scholarvault-ingest` 并给出目标 Vault 与 Zotero Key |
| **Claude Code** | `<workspace>/.claude/skills/scholarvault-ingest/` | 在对话中引用 `scholarvault-ingest` 技能并执行标准工作流 |
| **通用 CLI / 其他 Agent** | 任意目录（通过系统提示词引用 `SKILL.md`） | 按 `docs/workflow.md` 直接调用 `scholarvault` 子命令 |

### 第三步：常用科研指令示例

- **Stage 0 检索筛选**：
  > “帮我调研 [某研究主题] 近年 8–10 篇代表性论文，先按技术路线整理成带 DOI 和一句话核心机制的清单供我筛选，不要直接导入 Zotero。”
- **单篇深度精读（含原图裁切）**：
  > “使用 `scholarvault-ingest` 对 Zotero 条目 `ABCD1234` 做精读入库，笔记放到 `Notes/Systems/`，裁切论文的架构图和主实验图，并附 3 道技术思考题及解答。”
- **多篇汇总写组会汇报**：
  > “基于 `Notes/Systems/` 里我精读过的 4 篇论文，按总—分结构整理一份组会汇报 Markdown 放到 `Presentations/`，每篇先列清方案特点、创新点与 Pipeline 再展开。”
- **修订后风格自学习**：
  > “我在 Obsidian 里修改了刚生成的两篇笔记，请运行 `scholarvault learn` 分析我的改动，并更新 `.scholarvault/style-memory/`。”

---

## Vault 目录布局（v2 精简视图）

```text
ScholarVault/
├── Notes/                         # 按课题子目录组织的单篇融合主笔记
│   └── Systems/
│       └── 2024 - Example (ABCD1234).md
├── Knowledge/                     # 跨论文方法对比、算法谱系与专题沉淀
├── Presentations/                 # 组会汇报与专题分享 Markdown 稿件
├── _assets/                       # PyMuPDF 裁切的论文原图与自绘实验图
│   └── ABCD1234/
│       └── fig-architecture.png
└── .scholarvault/                 # 隐藏状态层（Obsidian 侧边栏默认不可见）
    ├── config.json                # v2 功能开关配置
    ├── fulltext/                  # 按页提取的 PDF 文本与源 PDF SHA-256
    ├── baselines/                 # AI 初始生成基线（供 changes / learn 对比）
    ├── revisions/                 # 替换前自动归档的历史版本快照
    ├── decisions/                 # 跨论文 Knowledge 更新决策记录
    ├── events/                    # 校验通过的幂等完成事件
    └── style-memory/              # 三层风格记忆（用户可随时审阅编辑）
        ├── anti-patterns.json     # Layer 1：硬性禁区规则
        ├── gold-anchors/          # Layer 2：代表性优质笔记/汇报结构锚点
        └── exemplars/             # Layer 3：真实编辑前后的具体范例对
```

---

## 三层风格记忆（Style Memory & `learn`）

传统单行 Prompt 很难记住长期积累的写作偏好。`ScholarVault v2` 将风格演化拆成三层透明可编辑的本地文件：

1. **Layer 1 · 反模式禁区（`anti-patterns.json`）**：沉淀明确禁止的写法（例如禁止八股审计表、禁止反问说教口吻、禁止夸张修辞、图表指标统一用 `↑ / ↓` 等）。仓库提供了开箱即用的起始模板 [`templates/anti-patterns.json`](skills/scholarvault-ingest/templates/anti-patterns.json)。
2. **Layer 2 · 金样锚点（`gold-anchors/*.md`）**：提炼你最满意的 2–3 篇历史学习笔记或组会稿的组织逻辑与行文密度，作为后续生成的结构参照。
3. **Layer 3 · 修订范例对（`exemplars/*.jsonl`）**：当你直接在 Obsidian 中修改笔记后，运行 `scholarvault learn --vault PATH` 自动扫描所有被修改的笔记与 `.scholarvault/baselines/` 的逐行增删差异，让 Agent 提炼具体的改写范例。

---

## CLI 命令速查

| 命令 | 作用 | 关键选项 |
| :--- | :--- | :--- |
| `scholarvault init` | 初始化 Vault 目录与配置 | `--v2`（推荐），`--no-report` |
| `scholarvault status` | 只读检查某篇论文当前所处阶段与下一步操作 | `--key KEY`（Zotero 关闭也可用） |
| `scholarvault ingest` | 通过 Zotero Local API 读取并缓存本地原 PDF | `--key KEY`，`--pdf-key PDF_KEY`，`--replace SHA256` |
| `scholarvault archive` | 离线导入本地 PDF 与元数据 JSON | `--paper paper.json`，`--pdf paper.pdf` |
| `scholarvault extract-visuals` | 用 PyMuPDF 渲染或裁切论文图表至 `_assets/<KEY>/` | `--pages 1,4`，`--dpi 200`，`--crop x0,y0,x1,y1`，`--pdf PATH` |
| `scholarvault record` | 校验引用与图片路径、写入笔记并保存基线 | `--kind note`，`--topic Topic`，`--slug Name`，`--backup-replace` |
| `scholarvault changes` | 查看单篇笔记相对生成基线的行级修改差异 | `--key KEY`，`--kind note` |
| `scholarvault learn` | 批量扫描全库已追踪笔记的人工修订差异 | `--vault PATH` |
| `scholarvault decide` | 登记该论文对 `Knowledge/` 的更新决策 | `--decision updated\|no-change`，`--page Knowledge/X.md`，`--reason` |
| `scholarvault finish` | 校验完整证据链 SHA-256 并写入幂等完成记录 | `--key KEY` |

详细状态码、失败恢复流程与 v1 兼容说明请参阅 [**完整工作流与恢复手册 (`docs/workflow.md`)**](docs/workflow.md)。

---

## 与 Zotero 双语翻译插件协同

如果你在 Zotero 中同时使用双语对照翻译插件（如 `zotero-pdf2zh`），同一文献条目下往往会并存**英文原版 PDF** 与**翻译后的 `.dual.pdf` / `.mono.pdf`**。

`scholarvault ingest` 内置了原版附件智能识别逻辑：自动过滤带有 `.dual`、`.mono`、`translated`、`中文`、`翻译` 等标记的派生 PDF，优先锁定英文原版 PDF 提取准确文本与页码，避免双语排版干扰页号锚定；你仍然可以在 Zotero 内直接阅读双语翻译版。

---

## 测试、CI 与贡献

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

测试套件使用程序动态生成的合成 PDF 与本地环回模拟 Zotero HTTP 服务，覆盖 v1/v2 初始化、隐藏全文层、课题子目录、`zotero://` 页码越界拦截、图片存在性检查、双语附件共存自动选原稿、并发写入锁、`learn` 差异扫描与幂等完成校验。仓库同时提供 Windows / Linux 跨平台 GitHub Actions 模板 [`examples/github-actions-tests.yml`](examples/github-actions-tests.yml)。

欢迎提交附带最小合成复现步骤的 Issue 或 Pull Request，详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 开源许可与致谢

本项目采用 [MIT License](LICENSE) 开源。项目设计受 [Zotero Analytical Workflow Skills](https://github.com/cheneternity/Zotero-Analytical-Workflow-Skills) 启发，公开代码、CLI 状态机、Agent Skill 与文档均为独立实现，底层基于 [Zotero Local API](https://www.zotero.org/support/dev/web_api/v3/local_api)、[pypdf](https://pypdf.readthedocs.io/) 与可选依赖 [PyMuPDF](https://pymupdf.readthedocs.io/)。
