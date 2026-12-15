# 复刻对照与设计说明

本文记录这个项目如何对应上游 [deep_research_from_scratch](https://github.com/langchain-ai/deep_research_from_scratch)，以及为了让它在本地可运行而做的工程化调整。

- 上游快照：`main` 分支，2026-12-15 下载
- 上游许可：MIT，Copyright (c) 2026 LangChain, Inc.
- 上游原始 README / 开发指南：[`UPSTREAM_README.md`](UPSTREAM_README.md)、[`UPSTREAM_CLAUDE.md`](UPSTREAM_CLAUDE.md)

---

## 1. 保真清单

### Notebook（原样保留）

| Notebook | 上游主题 | 本项目状态 |
| --- | --- | --- |
| `1_scoping.ipynb` | 用户澄清、研究简报生成、`Command` 路由、结构化输出 | 原样保留 |
| `2_research_agent.ipynb` | LLM 决策节点 + 工具节点的 ReAct 研究循环、Tavily + 内容摘要 | 原样保留 |
| `3_research_agent_mcp.ipynb` | MCP filesystem server、异步工具调用 | 原样保留 |
| `4_research_supervisor.ipynb` | Supervisor + 并行 researcher + 任务分派 | 原样保留 |
| `5_full_agent.ipynb` | Scope → Research → Write 端到端系统 | 原样保留 |

> ⚠️ 上游 Notebook 用 `%%writefile` 把代码写入 `src/`，而本项目的 `src/` 已经做了可配置化改造。完整执行 Notebook 会覆盖这些改造。Notebook 在这里作为「原始教程快照」保留，不应在生产代码之上直接运行其写入单元格。

此外，上游的 `CLAUDE.md` 指明「Notebook 是唯一应修改的源文件」。本项目保留了该文件作为文档快照，但当前代码库的开发约定已经改变：`src/` 是可直接维护的运行时代码，Notebook 是历史参考实现；两者的差异记录见下文。

### 代码结构（保留并适配）

| 上游模块 | 本项目 | 保留的接口/行为 |
| --- | --- | --- |
| `state_scope.py` | 同名 | `AgentInputState`、`AgentState`、`ClarifyWithUser`、`ResearchQuestion` |
| `state_research.py` | 同名 | `ResearcherState`、`ResearcherOutputState`、`Summary` |
| `state_multi_agent_supervisor.py` | 同名 | `SupervisorState`、`ConductResearch`、`ResearchComplete` |
| `research_agent_scope.py` | 同名 | `clarify_with_user`、`write_research_brief`、`scope_research` |
| `research_agent.py` | 同名 | `llm_call`、`tool_node`、`compress_research`、`should_continue`、`researcher_agent` |
| `research_agent_mcp.py` | 同名 | `agent_mcp`、MCP 文件系统工具配置、`think_tool` |
| `multi_agent_supervisor.py` | 同名 | `supervisor`、`supervisor_tools`、`supervisor_agent`、`get_notes_from_tool_calls` |
| `research_agent_full.py` | 同名 | `final_report_generation`、完整图、`agent`（另加 `build_full_agent(checkpointer=...)`） |
| `prompts.py` | 同名 | 所有研究/澄清/压缩/报告提示词保持原样 |
| `utils.py` | 同名 | `tavily_search`、`think_tool`、网页摘要、结果去重与格式化 |
| `langgraph.json` | 同名 | 5 个图的注册路径 |

---

## 2. 为什么上游代码不能直接作为长期服务运行

### 2.1 硬编码模型

上游每个模块在导入时执行类似：

```python
model = init_chat_model(model="anthropic:claude-sonnet-4-6")
summarization_model = init_chat_model(model="openai:gpt-4.1-mini")
supervisor_model = init_chat_model(model="anthropic:claude-sonnet-4-6")
```

这带来三个问题：

1. 用户必须同时有 OpenAI 与 Anthropic 凭据；
2. 无法把一个模型用于本地/兼容网关；
3. `import` 阶段就需要凭据，测试和离线使用困难。

**本项目**：节点在调用时按角色（`scope`、`supervisor`、`researcher`、`compressor`、`summarizer`、`writer`）懒加载模型；配置集中在 `config.py`，模型选择在 `.env`。

### 2.2 Windows 日期格式

上游：

```python
datetime.now().strftime("%a %b %-d, %Y")
```

`%-d` 是 glibc 扩展，Windows 的 MSVC 运行时拒绝该格式，会抛出 `ValueError: Invalid format string`。

**本项目**：

```python
now = datetime.now()
return f"{now:%a %b} {now.day}, {now.year}"
```

所有日期调用（包括注入提示词的日期）均复用这个实现。

### 2.3 未格式化的 Prompt 占位符

上游有两处提示词字符串包含占位符但在节点中没有传入参数：

- `research_agent_prompt` 的 `{date}`
- `compress_research_human_message` 的 `{research_topic}`

模型因此会看到字面量 `{date}` / `{research_topic}`。**本项目**在调用前完成 `.format(...)`，并补充了覆盖这些路径的端到端测试。

### 2.4 supervisor 的工具列表被同名函数遮蔽

上游在模块里写：

```python
supervisor_tools = [ConductResearch, ResearchComplete, think_tool]

async def supervisor_tools(state):
    ...
```

只要 `bind_tools(supervisor_tools)` 延迟到函数内部执行，`supervisor_tools` 就变成了函数对象。**本项目**把工具列表改名为 `SUPERVISOR_TOOLS`，节点函数名称保持 `supervisor_tools`。

### 2.5 notes 混入内部思考

上游 `get_notes_from_tool_calls` 取全部 `ToolMessage`，其中包含 `think_tool` 返回的内部反思。最终报告阶段应只基于外部研究结果。**本项目**过滤 `name == "think_tool"` 的消息。

### 2.6 messages 写回类型

上游最终节点写入：

```python
"messages": ["Here is the final report: " + final_report.content]
```

`add_messages` 期待消息对象；直接传字符串在不同 LangGraph 版本下行为不一致。**本项目**改为 `AIMessage(...)`。

### 2.7 研究循环没有硬预算

上游 researcher 提示词要求最多 5 次检索，但图中没有迭代计数与上限。**本项目**：

- 使用已有的 `tool_call_iterations` 字段累计模型轮次；
- 达到 `DEEP_RESEARCH_MAX_RESEARCHER_TOOL_CALLS` 时，用 `budget_notice` 节点为未完成的 tool call 补一条 ToolMessage，再进入压缩；
- 单次工具异常转换为错误 ToolMessage，研究可继续或正常收敛。

### 2.8 子研究员异常导致整组失败

上游 `asyncio.gather(*coros)` 默认 fail-fast 任一子研究员抛错即取消全部。本项目用 `return_exceptions=True` 保留成功结果，把失败信息作为 ToolMessage 交回 supervisor。

---

## 3. 新增能力

### 3.1 Tavily 可选 + DuckDuckGo 兜底

`search.py` 定义统一接口：

```python
class SearchProvider(Protocol):
    def search(query, max_results, topic, include_raw_content) -> dict: ...
```

- **Tavily**：官方客户端，保持与上游相同的响应结构。
- **DuckDuckGo**：`ddgs` 获取结果 + `httpx` 并行抓取正文（最多 4 个）+ `trafilatura` 抽取可读文本；失败则退回摘要。
- 自动过滤非 http(s) 的跳转链接；`auto` 后端命中相对 URL 时，回退到不依赖该解析器的后端组合。
- 通过 `DEEP_RESEARCH_SEARCH_PROVIDER=auto|tavily|duckduckgo` 强制选择。
- 测试通过 `set_search_provider_override(...)` 注入确定性 SearchProvider。

### 3.2 报告保存

`storage.py`：

- Markdown 正文保存在 `reports/时间戳-问题片段.md`
- JSON sidecar 保存 `query`、`research_brief`、`created_at`、模型、搜索 provider、字符数、用时、session
- 报告文件名会自动去掉 Windows 不允许的字符
- 同一秒内重名会自动加后缀

### 3.3 CLI

`cli.py` 使用 Rich 输出：

- 支持位置参数一次性研究；
- 无参数进入交互模式；
- 澄清问题在终端继续询问；
- 支持 `--model`、`--fast-model`、`--no-save`；
- 研究完成即写报告。

### 3.4 Web 工作台

`app.py` + `static/`：

- FastAPI，提供首页、健康检查、报告列表/下载；
- WebSocket `/ws/research` 每次连接就是一个研究会话，使用 UUID 作为 LangGraph `thread_id`；
- 在 `InMemorySaver` 上保存会话状态，支持澄清后续问、刷新恢复；
- 以 `subgraphs=True` + `stream_mode="updates"` 接收子图事件，映射为用户可读的阶段日志；
- 研究在后台任务中执行，WebSocket 接收循环同时处理用户消息与 `{"type":"cancel"}`；取消/断线会取消任务，取消时向客户端发出 `cancelled` 事件；
- 取消后同一 thread 不允许继续追加研究（存在 `research_brief` 但无 `final_report` 时直接返回错误），必须新建研究会话，避免在半个图状态上继续执行；
- 报告通过 `save_report` 保存并在浏览器端渲染 Markdown（marked + DOMPurify，本地 vendor，不依赖 CDN）；
- 报告文件和“最近报告”标题使用原始研究问题（第一条 HumanMessage），而不是用户澄清后的那条补充回答；
- 前端是纯 HTML/CSS/JS，无 Node 构建链；
- 前端体验：研究中止按钮（按钮或 `Esc`）、历史报告即可打开阅读的弹窗、可折叠报告目录、回到最新进展、简短取消状态提示、报告弹窗焦点陷阱与关闭后的焦点恢复；
- 设计令牌与布局支持 1440px 桌面与 390px 移动端；
- Web 入口是 `web_cli.py`：缺少 `--extra web` 依赖时给出针对 uv/pip 的安装提示。

### 3.5 依赖拆分

`pyproject.toml` 已按运行场景拆分 extras：

| Extra | 内容 |
| --- | --- |
| 基础依赖 | LangGraph/LangChain、OpenAI 兼容模型、搜索栈、Rich CLI |
| `web` | FastAPI、uvicorn |
| `notebooks` | Jupyter、ipykernel |
| `mcp` | `langchain-mcp-adapters` |
| `anthropic` | `langchain-anthropic` |
| `all` | 全部运行时功能 |
| `dev` | 测试、lint、类型检查与 Web 测试运行时 |

搜索栈保留在基础依赖中，因为研究 Agent 没有搜索就无法工作；Jupyter、MCP、Anthropic 与 Web 则不再强制进入核心环境。同时移除了源码未使用的 `langchain-community` 与 `langchain-tavily`。

### 3.6 配置与凭据提示

- `config.py` 加载当前目录与项目根目录的 `.env`；
- `llm.py` 维护角色覆盖与缓存，支持测试注入；
- `missing_credentials()` 对缺失的明显 Key 给出提醒，但不会阻断启动；
- `GET /api/health` 与新会话消息返回非敏感配置（不会返回 Key）。

---

## 4. 提示词与图的调用顺序

### Scope

```
START → clarify_with_user
          ├─ need_clarification=True  → END（追加 AIMessage 问题）
          └─ need_clarification=False → write_research_brief → END
```

使用 `InMemorySaver` 时，用户在同一 thread 回答后再次调用，消息历史会累积，`clarify_with_user` 可以判断问题是否已补充。

### Research

```
START → supervisor → supervisor_tools
          ├─ 仍有工具调用 → supervisor（循环）
          └─ ResearchComplete / 无工具 / 达到上限 → END（写入 notes）
```

- `ConductResearch` 调用通过 `asyncio.gather` 并行执行多个 `researcher_agent`；
- 每个 `researcher_agent` 拥有独立 `researcher_messages`；
- 每个 researcher 压缩后的发现成为 supervisor 的 `ToolMessage`；
- supervisor 的 `notes` 只收集这些 ToolMessage。

### Write

```
supervisor_subgraph 输出 notes → final_report_generation → END
```

最终报告提示词保留上游的「语言与用户消息一致」「Markdown 结构」「引用与 Sources 规则」等要求。

---

## 5. 测试矩阵

| 文件 | 测试点 | 数量 |
| --- | --- | --- |
| `tests/test_core.py` | 日期、结果去重、空结果提示、搜索工具、模型角色回退、DeepSeek 配置、provider 选择、报告写入/列表、slug、override 清理 | 9 |
| `tests/test_pipeline.py` | 完整 happy path、澄清后继续、多 session 隔离 | 3 |
| `tests/test_app.py` | 页面与静态资源、健康检查、WebSocket 研究 + 报告下载、澄清后续问 + 刷新恢复、消息长度校验、运行中取消 | 5 |
| `tests/test_packaging.py` | extras 拆分、测试依赖、版本元数据一致性 | 2 |
| **合计** | | **19** |

运行：

```bash
uv sync --extra dev
uv run --extra dev pytest
```

测试无需真实 Key，也不访问网络：`FakeChatModel` 脚本驱动 scope / supervisor / researcher / compressor / writer，`FakeSearchProvider` 返回固定来源。

### 已执行验证（本机）

- `ruff check src tests`：通过
- `node --check src/.../static/app.js`：通过
- `pytest`：19 passed
- `uv lock`：成功解析并更新到 v0.3.0（已把拆分掉的依赖从锁文件中移除）
- 真实 DuckDuckGo 搜索 + `trafilatura` 正文抽取：执行成功（得到 2 条结果及正文）
- **浏览器内自动化**：使用临时离线演示服务 + Playwright + 本机 Edge（无头）完成了界面回归，覆盖空状态、澄清、报告、目录跳转、历史报告阅读弹窗、回到最新、复制/下载、移动端布局；另用慢模型演示服务验证了停止按钮和 `cancelled` 状态。浏览器回归脚本依赖本机浏览器，没有纳入仓库的 pytest 依赖。
- 界面截图已放在 `docs/screenshots/`，截图使用离线示例数据。

---

## 6. 未复刻/未验证的部分

- 上游 Notebook 中已有的 LangSmith trace、eval 运行结果与外部链接未重新生成；
- 上游的 3 个 GitHub Actions 工作流未迁移（它们面向上游维护者的 Claude 代码审查）；
- 未集成 OpenAI Deep Research、Anthropic 或 Gemini 的原生深度研究 API；本项目复刻的是「从零构建」的 LangGraph 方案；
- 真实生产模型的输出质量、速率限制、上下文窗口差异需要按你的账户与供应商自行验证；
- Web 工作台仅本地单用户设计，不支持多租户与云端任务持久化。

这些边界与上游教程定位一致：它展示的是可复制、可修改的研究智能体架构，而不是某个托管 SaaS。
