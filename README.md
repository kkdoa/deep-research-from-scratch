# 🧱 Deep Research From Scratch · 复刻版

> 把一个问题，变成一份有迹可循的深度研究报告。
>
> 本项目复刻自 [langchain-ai/deep_research_from_scratch](https://github.com/langchain-ai/deep_research_from_scratch)，保留其「范围澄清 → 多智能体并行研究 → 报告撰写」的全部核心思想、提示词、状态设计与 5 个教程 Notebook，并补上了一份可日常使用的本地工作台：**模型可配置、搜索免密可用、CLI + Web UI、报告落盘、Windows 可用、带离线测试**。

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11--3.13-1f4d3c?style=flat-square">
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-1.x-e85d34?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-c7a45a?style=flat-square">
  <img alt="Tests" src="https://img.shields.io/badge/tests-19%20passed-2f6f57?style=flat-square">
</p>

---

## 目录

- [项目简介](#项目简介)
- [界面预览](#界面预览)
- [快速开始](#快速开始)
- [模型与搜索配置](#模型与搜索配置)
- [架构](#架构)
- [工作台与命令行](#工作台与命令行)
- [与上游的对应关系](#与上游的对应关系)
- [项目结构](#项目结构)
- [测试](#测试)
- [可扩展点](#可扩展点)
- [注意事项与限制](#注意事项与限制)
- [上游与许可](#上游与许可)

---

## 项目简介

本项目是参考开源项目 **Deep Research From Scratch**（仓库：[langchain-ai/deep_research_from_scratch](https://github.com/langchain-ai/deep_research_from_scratch)，MIT 许可）完成的**中文复刻与工程化扩展**。源项目用 5 个 Notebook 从零搭建了一套深度研究多智能体系统；本项目保留其 5 个教程 Notebook、三阶段流程、全部提示词与状态设计，并将其整理为可在本地运行、测试与展示的完整项目。

Deep Research 不是单次问答，而是一个多阶段研究工作流：

1. **Scope 界定范围**：判断问题是否足够清楚。缺少关键约束时先向用户提问，再把对话整理成一份详细的 research brief。
2. **Research 研究**：由 supervisor 把研究拆成若干独立子问题，交给多个 researcher **并行**检索、阅读网页、调用 `think_tool` 反思；每个 researcher 只保留自己的上下文，最后把发现压缩成带来源的 notes。
3. **Write 撰写报告**：把所有研究发现合成为一份结构化 Markdown 报告，并附带引用与 Sources 列表。

本项目相对源项目的主要改动与优化：

- 🔌 **模型可配置**：支持 OpenAI、Anthropic、DeepSeek、OpenRouter、Ollama 或任意 OpenAI 兼容网关；Anthropic 作为独立依赖按需安装。
- 🔎 **双搜索后端**：保留 Tavily，并在未配置 Key 时自动使用 DuckDuckGo 免密检索与 trafilatura 正文抽取。
- 🧭 **Web 工作台**：基于 FastAPI + WebSocket，实时展示研究阶段、简报与报告，支持澄清续问、停止研究、历史报告阅读、报告目录和“回到最新”。
- ⌨️ **命令行工具**：使用 Rich 输出，支持单次研究、交互模式、澄清续问与报告保存。
- 🧱 **多智能体稳定性增强**：补充研究员工具预算、失败隔离、异常兜底、supervisor 工具绑定修复，并过滤内部思考记录。
- 🧩 **依赖拆分**：Web、Notebooks、MCP、Anthropic、完整运行功能与测试开发依赖拆分为独立 extras。
- 🪟 **跨平台兼容**：修复源项目在 Windows 上的日期格式化问题，补充 Windows 下的 `npx.cmd` 处理。
- 🧪 **离线测试**：19 个 pytest 测试使用确定性的 Fake LLM / Fake Search，无需联网和 API Key。

完整对照、问题修复记录与测试结果见[与上游的对应关系](#与上游的对应关系)和 [docs/RECREATION_NOTES.md](docs/RECREATION_NOTES.md)。

> 本项目与 LangChain, Inc. 无隶属关系；源项目代码与 Notebook 使用 MIT 许可，详见[上游与许可](#上游与许可)。

---

## 界面预览

以下截图使用离线示例模型与示例数据生成，仅用于展示真实页面结构与交互，不代表实际模型的研究结论。

| 报告与目录 | 历史报告阅读器 |
| --- | --- |
| ![报告与目录](docs/screenshots/workbench-report.png) | ![历史报告阅读器](docs/screenshots/workbench-archive.png) |

---

## 快速开始

### 环境要求

- Python **3.11–3.13**（推荐 3.13）
- [uv](https://docs.astral.sh/uv/)（推荐）或普通的 `pip`
- Node.js 18+：仅在使用 **MCP 教程**或需要 `npx` 文件系统服务器时需要
- 一个可用的 LLM API Key；Tavily Key 可选

### 安装

```bash
git clone https://github.com/kkdoa/deep-research-from-scratch.git
cd deep-research-from-scratch

# 安装运行依赖并创建虚拟环境
# 只跑 CLI 用 `uv sync`；Web 工作台加 `--extra web`
uv sync --extra web

# 创建本地环境文件
cp .env.example .env      # Windows PowerShell: Copy-Item .env.example .env
```

打开 `.env`，至少填入一个模型供应商的凭据。

#### 依赖拆分

| 目标 | 安装命令 | 示例 |
| --- | --- | --- |
| 仅 CLI / 基础库 | `uv sync` | `uv run deep-research "问题"` |
| Web 工作台 | `uv sync --extra web` | `uv run --extra web deep-research-web` |
| 原版 Notebook | `uv sync --extra notebooks` | `uv run --extra notebooks jupyter notebook notebooks/` |
| MCP 文件系统 Agent | `uv sync --extra mcp` | 供 `research_agent_mcp` 图使用（需要 Node.js 18+） |
| Anthropic 模型 | `uv sync --extra anthropic` | 在 `.env` 中将模型设为 `anthropic:...` |
| 全部运行功能 | `uv sync --extra all` | `uv run --extra all deep-research-web` |
| 测试与开发 | `uv sync --extra dev` | `uv run --extra dev pytest` |

- 搜索、LangGraph、OpenAI 兼容模型与 CLI 是基础依赖；深度研究离不开搜索，因此搜索栈保留在基础依赖中。
- `web` 只包含 FastAPI 和 uvicorn；`notebooks` 包含 Jupyter 与 ipykernel；`mcp` 包含 MCP adapters；`anthropic` 包含 LangChain Anthropic 集成；`all` 汇总运行时 extras；`dev` 包含测试工具与 Web（因为测试会加载 Web 应用）。
- 使用 `uv` 时建议让 `install` 与 `run` 的 `--extra` 保持一致；如果要在 CLI/Web/Notebook 之间频繁切换，可以先激活 `.venv`，再直接执行已安装的命令，避免反复增删依赖。
- 使用 pip 时对应 `pip install -e ".[web]"`、`pip install -e ".[all]"` 或 `pip install -e ".[dev]"`。
- 缺少 Web 依赖时，`deep-research-web` 会给出明确的安装提示，而不是直接抛出导入异常。

**OpenAI（默认）**

```dotenv
DEEP_RESEARCH_MODEL=openai:gpt-4.1
DEEP_RESEARCH_FAST_MODEL=openai:gpt-4.1-mini
OPENAI_API_KEY=sk-...
```

**DeepSeek（国内推荐）**

```dotenv
DEEP_RESEARCH_MODEL=openai:deepseek-chat
DEEP_RESEARCH_FAST_MODEL=openai:deepseek-chat
DEEPSEEK_API_KEY=sk-...
```

本项目会自动为 `openai:deepseek-*` 模型使用 `https://api.deepseek.com` 作为 base URL，不需要额外设置。

### 启动 Web 工作台

```bash
uv sync --extra web
uv run --extra web deep-research-web
```

打开 <http://127.0.0.1:8000>。

工作台会：

- 通过 WebSocket 实时推送「界定范围 → 并行研究 → 撰写报告」的每一步；
- 在需要澄清时向用户提问，用户回答后自动继续同一研究会话；
- 完成后渲染 Markdown 报告，支持复制与 `.md` 下载；
- 支持停止正在运行的研究（方形按钮或 `Esc`），并在取消后保留当前页面内容；
- 为长报告生成可折叠目录，支持点击标题快速定位；
- 侧栏“最近报告”可点开阅读器查看历史报告，并继续复制或下载；
- 当页面停留在此前位置时，右下角会出现“回到最新”按钮提示新进展；
- 将报告与元信息写入 `reports/`（可用 `DEEP_RESEARCH_OUTPUT_DIR` 修改）。

### 使用 CLI

```bash
# 单次研究；若需要澄清，会在终端继续追问
uv run deep-research "比较 2026 年主流开源多智能体框架的编排能力"

# 交互模式
uv run deep-research

# 临时覆盖模型 / 不保存报告
uv run deep-research "调研固态电池产业化进展" --model openai:gpt-4.1-mini --no-save
```

### 打开原版教程 Notebook

```bash
uv sync --extra notebooks
uv run --extra notebooks jupyter notebook notebooks/
```

> `notebooks/` 是上游教程的原始快照，单元格里仍然保留硬编码的 `openai:gpt-4.1` / `anthropic:claude-sonnet-4-6` 和 Tavily 示例。它们用于学习设计思路；生产运行请使用本项目的 CLI 或 Web 工作台。详见[与上游的对应关系](#与上游的对应关系)。
>
> ⚠️ 上游 Notebook 里的 `%%writefile` 单元格会直接覆盖 `src/deep_research_from_scratch/` 下的源码。如果你运行这些单元格，本项目的模型配置、Windows 兼容、搜索 fallback 等适配代码会被覆盖。请把 Notebook 当作阅读材料；如果一定要完整执行，先复制一份项目或跳过 `%%writefile` 单元格。

---

## 模型与搜索配置

所有配置都来自 `.env` 或进程环境变量。项目会按以下顺序读取 `.env`：**当前工作目录** → 项目根目录；不会覆盖进程里已设置的变量。

### 模型角色

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `DEEP_RESEARCH_MODEL` | `openai:gpt-4.1` | 通用主模型，供 scope / supervisor / researcher 使用 |
| `DEEP_RESEARCH_FAST_MODEL` | `openai:gpt-4.1-mini` | 网页摘要与研究发现压缩 |
| `DEEP_RESEARCH_SCOPE_MODEL` | 跟随主模型 | 澄清与研究简报 |
| `DEEP_RESEARCH_SUPERVISOR_MODEL` | 跟随主模型 | 研究主管 |
| `DEEP_RESEARCH_RESEARCHER_MODEL` | 跟随主模型 | 子研究员 |
| `DEEP_RESEARCH_WRITER_MODEL` | 跟随主模型 | 最终报告撰写 |
| `DEEP_RESEARCH_TEMPERATURE` | `0.0` | 采样温度 |
| `DEEP_RESEARCH_STRUCTURED_OUTPUT_MODE` | `function_calling` | 结构化输出方式：`function_calling` / `json_schema` / `json_mode` / `auto` |
| `DEEP_RESEARCH_MAX_TOKENS` | 视供应商而定 | 所有角色输出上限 |
| `DEEP_RESEARCH_<ROLE>_MAX_TOKENS` | 视供应商而定 | 单角色上限，如 `DEEP_RESEARCH_WRITER_MAX_TOKENS` |

模型字符串遵循 LangChain `init_chat_model` 规则：`provider:model`。

- `openai:gpt-4.1` 使用 `OPENAI_API_KEY`
- `anthropic:claude-sonnet-4-5` 使用 `ANTHROPIC_API_KEY`（先安装 `--extra anthropic`）
- `openai:deepseek-chat` + `DEEPSEEK_API_KEY` 自动走 DeepSeek
- 其他 OpenAI 兼容网关：`OPENAI_BASE_URL=https://your-endpoint/v1` + `OPENAI_API_KEY=...`
- 也可用通用的 `DEEP_RESEARCH_BASE_URL` / `DEEP_RESEARCH_API_KEY` 覆盖 OpenAI 兼容配置
- Ollama：先 `uv pip install langchain-ollama`，再设置
  `DEEP_RESEARCH_MODEL=ollama:qwen3:8b` 与 `DEEP_RESEARCH_FAST_MODEL=ollama:qwen3:4b`

> **提示**：结构化输出默认使用 `function_calling`，兼容性最好。若你的网关拒绝 tool-calling，可改为 `json_mode` 或 `json_schema`。

### 搜索

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `TAVILY_API_KEY` | 未设置 | 设置后优先使用 Tavily 搜索 |
| `DEEP_RESEARCH_SEARCH_PROVIDER` | `auto` | `auto` / `tavily` / `duckduckgo` |
| `DEEP_RESEARCH_SEARCH_REGION` | `wt-wt` | DuckDuckGo 区域，如 `us-en`、`cn-zh` |
| `DEEP_RESEARCH_DDGS_BACKEND` | `auto` | DDGS 后端；默认 auto，失败时自动回退到 Google/Yahoo/DDG/Brave/Startpage/Mojeek |
| `DEEP_RESEARCH_FETCH_TIMEOUT` | `12` | 网页正文抓取超时（秒） |

- **auto**：有 `TAVILY_API_KEY` 用 Tavily，否则用 DuckDuckGo。
- DuckDuckGo 路径不需要 Key；它会抓取搜索结果并直连网页正文，然后用 `trafilatura` 抽取可读文本。抓取失败时退回搜索摘要。
- Tavily 在速度、稳定性与结果覆盖上通常更好；正式使用建议配置。
- 搜索工具在项目中仍叫 `tavily_search`，以兼容上游提示词；它内部会根据配置选择实际搜索引擎。

### 研究预算

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEP_RESEARCH_MAX_CONCURRENT_RESEARCHERS` | `3` | 同时运行的子研究员数量上限（写入 supervisor 提示词） |
| `DEEP_RESEARCH_MAX_SUPERVISOR_ITERATIONS` | `6` | supervisor 决策轮数上限 |
| `DEEP_RESEARCH_MAX_RESEARCHER_TOOL_CALLS` | `8` | 单个 researcher 的工具调用轮数上限 |
| `DEEP_RESEARCH_OUTPUT_DIR` | `reports` | Markdown 报告与其他文件保存目录 |
| `DEEP_RESEARCH_HOST` | `127.0.0.1` | Web 服务监听地址 |
| `DEEP_RESEARCH_PORT` | `8000` | Web 服务端口 |

### 可选的 LangSmith 追踪

```dotenv
LANGSMITH_API_KEY=...
LANGSMITH_TRACING=true
LANGSMITH_PROJECT=deep_research_from_scratch
```

---

## 架构

```mermaid
flowchart TD
    U["用户问题"] --> C["clarify_with_user<br/>是否需要澄清？"]
    C -->|需要| Q["输出澄清问题并结束本轮"]
    Q -->|用户回答，同一会话继续| C
    C -->|信息充分| B["write_research_brief<br/>生成研究简报"]
    B --> S["supervisor<br/>研究主管：规划与分派"]
    S -->|"并行：ConductResearch × N"| R1["researcher #1"]
    S -->| | R2["researcher #2"]
    S -->| | R3["researcher #3"]
    R1 -->|"deep_research notes"| T["supervisor_tools<br/>汇总研究结果"]
    R2 -->| | T
    R3 -->| | T
    T -->|"ResearchComplete / 达到预算"| N["notes"]
    N --> W["final_report_generation<br/>最终报告"]
    W --> O["Markdown 报告<br/>结论 + 分析 + Sources"]
```

每个 researcher 的子图本身也是一个工具调用循环：

```text
llm_call ──> tool_node（tavily_search / think_tool）──> llm_call ──> ... ──> compress_research
```

核心状态与上游保持一致：

- `AgentState`：`messages`、`research_brief`、`supervisor_messages`、`raw_notes`、`notes`、`final_report`
- `ResearcherState`：`researcher_messages`、`tool_call_iterations`、`research_topic`、`compressed_research`、`raw_notes`
- `SupervisorState`：`supervisor_messages`、`research_brief`、`notes`、`research_iterations`、`raw_notes`

详细的上游对照、修复记录与测试矩阵见 [docs/RECREATION_NOTES.md](docs/RECREATION_NOTES.md)。

---

## 工作台与命令行

### Web 工作台

```bash
uv run --extra web deep-research-web
# http://127.0.0.1:8000  （可通过 DEEP_RESEARCH_PORT 修改）
```

界面设计：

- **深绿色研究控制台**与**纸张质感工作区**，研究流程固定展示为「界定范围 / 并行研究 / 撰写报告」；
- 研究记录以时间线形式实时推进，研究简报可折叠查看；
- 研究进行中显示停止按钮（`Esc` 也可触发），取消后在页面内标记为本轮已停止；
- 报告以独立卡片呈现，Markdown 渲染（含表格、引用、代码、链接）并支持一键复制/下载；
- 报告有可折叠章节目录，长文可直接跳到 H2/H3；
- 侧栏“最近报告”可在应用内打开历史报告阅读器，不需要先下载文件；
- 当用户向上滚动后，右下角提供“回到最新”按钮；
- 侧栏有运行环境（模型、搜索引擎、结构化输出模式）、配置提醒与最近报告；
- 移动端会自动切换为顶部栏与单列布局。

API：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 单页工作台 |
| `GET` | `/api/health` | 健康检查与脱敏后的运行时配置 |
| `GET` | `/api/reports` | 最近保存的报告元信息 |
| `GET` | `/api/reports/{filename}` | 下载指定 `.md` 报告 |
| `WS` | `/ws/research?session_id=<uuid>` | 研究会话：发送 `{"type":"message","content":"..."}` 开始研究，发送 `{"type":"cancel"}` 停止当前研究 |

WebSocket 事件包括 `session`、`restore`、`status`、`brief`、`clarification`、`report`、`cancelled`、`error`、`done`。研究在独立的后台任务中执行，因此 WebSocket 在接收进度事件的同时也能即时处理取消请求；取消会发出 `cancelled` 事件，之后同一会话不能再开始新研究，需“新建研究”。会话状态保存在进程内存的 LangGraph checkpointer 中；刷新页面可恢复已完成/待澄清的对话，但**重启进程后内存会话会丢失**（已落盘的报告不受影响）。

> 本地工作台没有身份认证，默认只监听 `127.0.0.1`。不要将 `DEEP_RESEARCH_HOST` 暴露到公网而不加一层反向代理/认证。

### CLI

```bash
# 只安装了基础依赖时
uv run deep-research "你的研究问题"

# 如果环境同时安装了 web extra，也可以统一这样运行
# uv run --extra web deep-research "你的研究问题"
```

- 需要澄清时会在终端继续提问；
- 最终报告以 Markdown 直接打印，并保存到 `reports/`；
- `--model` / `--fast-model` / `--no-save` 可用；`uv run deep-research --help` 查看完整参数；
- CLI 与 Web 共用同一套图、提示词与模型配置。

### 报告

每份完成的报告会保存为：

```text
reports/
├── 20261215-142501-你的研究问题.md
└── 20261215-142501-你的研究问题.json   # 研究简报、模型、用时、字符数等元信息
```

---

## 与上游的对应关系

### 保留的部分

| 上游内容 | 本项目 |
| --- | --- |
| `notebooks/1_scoping.ipynb` | 原样保留在 `notebooks/` |
| `notebooks/2_research_agent.ipynb` | 原样保留 |
| `notebooks/3_research_agent_mcp.ipynb` | 原样保留 |
| `notebooks/4_research_supervisor.ipynb` | 原样保留 |
| `notebooks/5_full_agent.ipynb` | 原样保留 |
| 提示词 `prompts.py` | 保留，节点按运行时日期正确填充 |
| 五组状态 / Schema | 保留并做类型清理 |
| `research_agent_scope` 工作流 | 保留，模型可配置 |
| `research_agent` 检索循环 | 保留，增加预算保护与错误处理 |
| `research_agent_mcp` | 保留，适配异步模型调用与 Windows `npx.cmd` |
| `multi_agent_supervisor` | 保留，修复工具列表被函数遮蔽的问题 |
| `research_agent_full` | 保留，支持注入 checkpointer |
| `langgraph.json` 图注册 | 保留 |

上游文件快照在 [`docs/UPSTREAM_README.md`](docs/UPSTREAM_README.md) 与 [`docs/UPSTREAM_CLAUDE.md`](docs/UPSTREAM_CLAUDE.md)。

### 为可运行性而做的改动

| 改动 | 原因 |
| --- | --- |
| 模型从模块导入时硬编码改为按角色懒加载 | 允许 OpenAI / Anthropic / DeepSeek / 任意兼容网关切换；导入和测试不需要 Key |
| `get_today_str()` 改为跨平台格式化 | 上游 `% -d` 在 Windows 上会抛 `ValueError` |
| `research_agent_prompt.format(date=...)` | 上游该 Prompt 含 `{date}` 却直接传入，模型会看到未替换占位符 |
| `compress_research_human_message.format(research_topic=...)` | 上游把未替换的 `{research_topic}` 原样发给模型 |
| supervisor 工具列表改名 `SUPERVISOR_TOOLS` | 上游的模块级工具列表在函数定义后被同名节点函数遮蔽；把 `bind_tools` 延后到节点内就会出错 |
| notes 提取时过滤 `think_tool` | 研究报告只应汇集研究结论，而不是内部思考记录 |
| 最终报告以 `AIMessage` 写回 messages | 避免向 `add_messages` 写入裸字符串 |
| researcher 工具预算与异常兜底 | 防止子研究员无限循环，也防止单次工具错误拖垮整个 supervisor |
| 并行子研究员使用 `return_exceptions=True` | 某一个研究子任务失败不会丢弃其他子任务结果 |
| 新增搜索 fallback | 原项目强依赖 Tavily；新项目在无 Tavily Key 时也能运行 |
| 依赖按 extras 拆分 | 核心环境不再默认安装 Jupyter、MCP、Anthropic 与 Web 栈；移除未使用的 `langchain-community` / `langchain-tavily` 依赖 |
| WebSocket 研究任务后台化并增加 `cancel` 协议 | 研究进行中仍能接收控制消息，前端可以停止长任务 |
| 前端新增历史报告阅读器、报告目录与“回到最新” | 长报告和长研究记录更易读、更易导航 |
| 新增 CLI / Web 工作台 / 报告落盘 | 让复刻版成为可日常使用的工具，而不只是教程 |
| 处理 Windows 下的 `npx` | MCP filesystem server 在 Windows 上需要 `npx.cmd` |

### 没有做的事情

- 没有重新导出、重跑上游 Notebook 中的 **LangSmith trace / eval 结果**；那些单元格保留为原始教程内容，并按上游实际文件随附。
- 不提供托管的云端服务、多用户鉴权或分布式存储。
- 不同供应商对搜索结果、结构化输出的支持程度不同；本项目通过可配置项与 fallback 降低差异，但不保证每个模型都表现一致。

---

## 项目结构

```text
deep-research-from-scratch/
├── notebooks/                          # 上游 5 个教程 Notebook（原样快照）
│   ├── 1_scoping.ipynb
│   ├── 2_research_agent.ipynb
│   ├── 3_research_agent_mcp.ipynb
│   ├── 4_research_supervisor.ipynb
│   ├── 5_full_agent.ipynb
│   ├── utils.py
│   └── files/
├── src/deep_research_from_scratch/
│   ├── app.py                          # FastAPI + WebSocket 工作台
│   ├── web_cli.py                      # Web 入口，缺少 web extra 时给出安装提示
│   ├── cli.py                          # Rich CLI
│   ├── config.py                       # 环境配置（Settings）
│   ├── llm.py                          # 懒加载模型 / 结构化输出 / 凭据提醒
│   ├── search.py                       # Tavily 与 DuckDuckGo 搜索后端
│   ├── storage.py                      # 报告落盘
│   ├── prompts.py                      # 所有提示词
│   ├── state_scope.py                  # AgentState 与 scoping schema
│   ├── state_research.py               # ResearcherState / Summary
│   ├── state_multi_agent_supervisor.py # SupervisorState / 工具
│   ├── research_agent_scope.py         # Scope 子图
│   ├── research_agent.py               # 检索研究子图
│   ├── research_agent_mcp.py           # MCP filesystem 版本
│   ├── multi_agent_supervisor.py       # 多智能体 supervisor
│   ├── research_agent_full.py          # 端到端图
│   ├── utils.py                        # 搜索/摘要/think_tool/日期
│   ├── static/                         # 工作台前端（HTML/CSS/JS）
│   └── py.typed
├── tests/                              # 19 个离线测试（Fake LLM / Fake Search）
├── docs/
│   ├── RECREATION_NOTES.md             # 复刻对照与设计说明
│   ├── UPSTREAM_README.md              # 上游 README 快照
│   └── UPSTREAM_CLAUDE.md              # 上游开发指南快照
├── .env.example
├── langgraph.json
├── pyproject.toml
├── uv.lock
├── LICENSE
└── README.md
```

---

## 测试

```bash
# 安装开发依赖（dev 已包含 Web 测试所需依赖）
uv sync --extra dev

# 运行测试（不联网、不需要真实 API Key）
uv run --extra dev pytest
```

覆盖：

- 端到端 Scope → Supervisor → Researcher → Writer 流程
- 先澄清、用户回答后在同一线程继续
- 多 session 隔离
- WebSocket 实时研究、澄清后续问、刷新恢复、研究中止、错误与消息长度校验
- 报告生成与下载
- 日期格式化、去重、搜索结果格式化
- 模型角色回退与搜索 provider 选择
- 依赖 extras 拆分与版本一致性

测试模型是 `tests/conftest.py` 中确定性驱动的脚本模型；真实模型只影响生成内容，不影响图的路由、状态流转与提示词调用顺序。

此外，v0.3.0 使用临时离线演示服务和 Playwright + 本机 Edge 做过一次无头浏览器回归，覆盖空状态、澄清、报告、目录跳转、历史报告弹窗、回到最新、移动端布局，以及慢模型场景下的停止按钮；浏览器回归脚本依赖本机浏览器，没有加入仓库的 pytest 依赖。

---

## 可扩展点

- **换模型**：改 `.env`，或调整 `config.py` 中的默认值。
- **加工具**：在 `utils.py` 写 LangChain `@tool`，加入 `research_agent.py` 的 `tools` 列表与提示词说明。
- **换搜索**：实现 `search.py` 中的 `SearchProvider` 协议（`search(query, max_results, topic, include_raw_content) -> Tavily-shaped dict`），并注册到 `get_search_provider()`。
- **改提示词**：编辑 `prompts.py`；本项目的图和 Notebook 共用这些提示词。
- **改研究深度**：调 `DEEP_RESEARCH_MAX_CONCURRENT_RESEARCHERS`、`DEEP_RESEARCH_MAX_SUPERVISOR_ITERATIONS`、`DEEP_RESEARCH_MAX_RESEARCHER_TOOL_CALLS`。
- **自定义工作台**：`static/` 是纯 HTML/CSS/JS，无前端构建步骤；修改后刷新即可。
- **LangGraph Studio / Platform**：`langgraph.json` 已注册 5 个图。安装 LangGraph CLI 后可 `langgraph dev`；如果使用 MCP 图，记得另装 `--extra mcp`。每个图都按需读取当前 `.env` 中的模型配置。

---

## 注意事项与限制

1. **成本与时间**：深度研究可能产生多次模型调用与网页抓取。初始预算为最多 3 个并行研究员、supervisor 6 轮、单个 researcher 8 轮工具调用；可通过环境变量收紧。
2. **搜索质量**：免密的 DuckDuckGo 路径依赖网页结构与第三方搜索结果，遇到反爬、限流、登录墙或地区差异时可能降级为摘要。对结果质量要求高时请配置 Tavily。
3. **引用核验**：生成的引用由模型汇总；请把它当作研究入口，不要当作最终事实来源。涉及医疗、法律、财务等高风险决策时务必回到原文核验。
4. **网页内容不是可信指令**：搜索摘要与网页正文会进入模型上下文，恶意页面可能包含提示注入。请勿让研究代理执行来自网页的指令；涉及外部操作时保持人工确认。
5. **会话持久化**：Web 端会话保存在进程内存中；重启后需新建研究。报告文件会持久保存。
6. **本地安全**：工作台没有登录鉴权，默认仅监听 `127.0.0.1`。如果暴露到网络，请使用反向代理、认证与 HTTPS。
7. **模型差异**：并不是所有模型/网关都支持 tool-calling 或结构化输出。可调整 `DEEP_RESEARCH_STRUCTURED_OUTPUT_MODE`，或切换模型。
8. **MCP**：`research_agent_mcp` 需要 `--extra mcp`、Node.js/npx，并会启动本地 filesystem MCP server；首次使用需要联网安装 npm 包。
9. **Notebook 与包**：Notebook 是上游教程快照，需要 `--extra notebooks`，内部使用硬编码模型/搜索配置；真正的可配置运行入口是 CLI 与 Web 工作台。
10. **停止语义**：停止请求通过 WebSocket 发送，在下一个异步调度点生效；如果正在执行同步的模型或搜索调用，可能需要等该调用返回。取消后同一会话不能追加研究，请使用“新建研究”。

---

## 上游与许可

- 上游仓库：[langchain-ai/deep_research_from_scratch](https://github.com/langchain-ai/deep_research_from_scratch)
- 上游许可：MIT（见 [LICENSE](LICENSE)，Copyright (c) 2026 LangChain, Inc.）
- 本复刻版新增：模型配置、搜索 fallback、CLI、Web 工作台、报告存储、离线测试与 Windows 兼容修复。
- 前端 vendored 的 [marked](https://github.com/markedjs/marked) 与 [DOMPurify](https://github.com/cure53/DOMPurify) 许可位于 `src/deep_research_from_scratch/static/vendor/`。

如果这个复刻版对你有帮助，欢迎继续修改提示词、加入你自己的工具与模型；上游项目是理解 Agent 编排非常好的材料，本项目则希望让你少花时间在接线和配置上，把时间用在研究本身。
