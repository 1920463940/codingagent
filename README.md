# Mini Coding Agent

一个用于课程演示的多轮本地代码助手。项目通过 **LLM + ToolRegistry + Agent Loop + AgentSession** 展示模型如何持续理解对话、查看项目、读取代码、修改文件、运行测试，并根据工具结果继续工作。项目兼容课程 `exercises/_env.py` 配置模式，可在本地或 CNB 环境运行。

当前版本为 **V1.13**：在稳定一键启动和 Codex-like Agent Workspace 基础上，新增可恢复的多对话能力。每个 Web 对话拥有独立 `AgentSession`、消息上下文、summary、Skills、Trace、Changes、Report 和 Terminal，后端重启后可从 `.web-data/conversations/` 恢复历史对话并继续交流；全局仍保持单任务串行执行。

## 版本里程碑

| 版本 | 能力 |
| --- | --- |
| V1.1-A | `AgentSession` 保存多轮会话 |
| V1.1-B | CLI 连续对话及 `/history`、`/clear`、`/new` 等命令 |
| V1.1-C | ContextManager 滑动窗口，完整保留 tool_calls/tool result |
| V1.2-A | 只读 `git_status` / `git_diff` 工具 |
| V1.2-B | `write_file` / `edit_file` 执行前展示计划并等待用户确认 |
| V1.2-C | 记录最近一次修改集，支持 `/changes`、确认式 `/rollback` 和 pytest 失败提示 |
| V1.2-D | 新增单文件文本 `apply_patch`，接入写入确认、修改记录和手动回滚 |
| V1.3-A | 新增 `/trace` 和 `/report`，展示最近一次任务轨迹和 Markdown 报告 |
| V1.4-A | ContextManager 升级为真实 token 预算裁剪 |
| V1.4-B | 超出 token budget 时生成安全的模板式 summary message，不调用真实 LLM |
| V1.4-C | 新增 `/context` 和 `/context-detail`，展示上下文管理状态 |
| V1.5 | 新增离线 eval 评测集与稳定性基准 |
| V1.6 | 新增 CNB CI 自动测试，push 后运行 pytest、离线 eval 和 py_compile |
| V1.7 | 新增课堂演示脚本、答辩流程、`demo_workspace` 和 `demo_check` |
| V1.8 | 新增 JSON 持久化长期记忆 LongTermMemory |
| V1.9 | 新增 VectorMemory 与离线语义搜索 `/semantic-memory` |
| V1.10 | 新增本地 Web UI Lite：FastAPI API、三栏 React Console、轮询状态、写入确认弹窗和 Memory 面板 |
| V1.11 | 新增 `start.sh` / `stop.sh` 一键启动与停止 Web UI，支持 CNB 动态预览域名；Web UI 升级为 Workspace Header、任务列表、主执行区、Inspector 和只读 Terminal 的工作台布局 |
| V1.13 | Web UI 新增可恢复多对话：对话级 `AgentSession`、磁盘持久化、重启恢复、conversation-scoped approval 和全局单任务串行 |

## 核心模块

- `_env.py`：课程共用的本地/CNB 环境配置、OpenAI 兼容客户端和流式响应聚合。
- `llm.py`：通过 `_env.py` 封装课程 LLM 调用，并保留简单 token 估算。
- `tools.py`：注册 Python 函数，生成课程兼容或 strict 增强的 OpenAI function schema，并执行工具。
- `agent.py`：循环处理模型回复、工具参数、工具结果、写入审批和最大迭代次数。
- `session.py`：保存当前进程内的多轮消息、trace、changes、context observation，并接入长期记忆手动管理。
- `context.py`：基于 token budget 裁剪多轮消息，生成安全 summary message，并保护 tool_calls/tool result 链。
- `changes.py`：记录当前会话最近一次 Agent 修改集，并使用工作区路径校验执行手动回滚。
- `memory.py`：提供短期关键字搜索 `Memory`、JSON 持久化 `LongTermMemory` 和离线向量记忆 `VectorMemory`。
- `coding_tools/`：安全的目录、读取、写入、补丁、Git 只读和测试命令工具。
- `main.py`：组装依赖并提供交互式命令行入口。
- `web/backend/`：FastAPI 本地 API，复用 `AgentSession`、`ContextManager`、`VectorMemory` 和现有工具注册逻辑。
- `web/frontend/`：Vite + React + TypeScript Codex-like Agent Workspace，包含任务列表、主执行区、Inspector、Memory、Skills 和只读 Terminal。
- `start.sh` / `stop.sh`：一键启动/停止本地 Web UI，管理 `.venv`、前端依赖、后台进程、日志和 CNB 预览地址。

## 安装

需要 Python 3.10 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

本地运行可复制 `.env.example` 为 `.env`，配置：

```env
API_KEY=your_api_key_here
BASE_URL=https://your-openai-compatible-endpoint/v1
MODEL_ID=glm-5.0
LLM_TIMEOUT=60
```

在 CNB 环境中，`_env.py` 可自动使用 `CNB_API_ENDPOINT`、`CNB_REPO_SLUG`、`CNB_TOKEN` 连接课程模型网关。不要提交 `.env`。

## 运行

### 一键启动 Web UI

在 CNB Workspace 或本地 Linux shell 中，项目根目录执行：

```bash
./start.sh
```

成功后，脚本标准输出只包含一行前端地址。CNB 中会输出形如：

```text
https://xxxxxx-5173.cnb.run
```

本地非 CNB 环境会输出：

```text
http://127.0.0.1:5173
```

`start.sh` 会自动创建 `.venv`、安装 Python 依赖、检查或安装私有 Node.js LTS、安装前端依赖、启动后端 `8000` 与前端 `5173`，并确认 `http://127.0.0.1:8000/api/health` 和 `http://127.0.0.1:5173/api/health` 均可访问。CNB 中会根据 `CNB_VSCODE_PROXY_URI` 动态计算当前预览 Host，不会把随机域名写进 Git 工作区。

停止后台服务：

```bash
./stop.sh
```

运行日志和 PID 保存在 `.run/`，私有 Node.js 安装在 `.tools/`，这些目录不会提交。

### Codex-like Agent Workspace

Web UI 是本地单用户、全局单任务串行的 Agent Workspace，不替代 CLI，也不重新实现 Agent Loop。页面由五个区域组成：

- 顶部 Workspace Header：显示工作区、状态、后端连接、模型占位和左右栏/终端切换，不展示 Token、API Key、CNB_TOKEN 或完整内部路径。
- 左侧任务列表：支持新建、搜索、状态筛选、打开、重命名、复制标题、查看报告和删除；运行中或等待审批的任务不能删除。
- 中间主执行区：显示当前任务、用户输入摘要、Agent 最终回答、工具结果折叠卡片、写入审批区域和底部 Composer。运行中或等待审批时不能重复启动任务。
- 右侧 Inspector：包含 Trace、Diff / Changes、Context、Memory、Skills、Report。Trace、Changes、Context 和 Report 继续读取后端结果；Memory 保持手动管理，不会自动注入 Agent prompt。
- 底部 Terminal：只读显示已有安全工具产生的 pytest、bash 白名单、py_compile、stderr、traceback 或构建错误摘要；它不是任意 Shell，不提供命令输入框，不新增 unrestricted shell API。

Web 写入确认仍通过后端 approval callback：当 Agent 请求 `write_file`、`edit_file` 或 `apply_patch` 时，前端只能调用 approval API 允许或拒绝，不能直接执行写入工具。Git 能力仍是只读 `status` / `diff`，Bash 仍使用现有白名单和 `shell=False`。

V1.11 Workspace 额外提供兼容任务历史、只读终端输出和 instruction-only Skills API。Skills 只允许管理 `.agents/skills/<skill-slug>/SKILL.md`，不会执行脚本、不会扩大文件权限，也不会绕过审批。

V1.13 Workspace 将左侧任务升级为真实多对话列表。每个对话都会保存可恢复的 `AgentSession` 消息链，包括 `system`、`user`、`assistant`、`assistant.tool_calls`、`tool`、`tool_call_id` 和 summary message；运行时对象如 LLM client、工具注册表、线程、锁、Event 和 approval callback 不会被序列化。对话数据写入 `.web-data/conversations/<uuid>.json`，该目录不会提交到仓库。后端重启后，已完成、失败或空闲对话可继续使用；重启前仍在 `running` 或 `waiting_approval` 的对话会标记为 `interrupted`，不会自动恢复未完成写入或旧 pending approval。

### CLI

```powershell
.\.venv\Scripts\python.exe main.py
```

也可以直接使用跨平台形式：

```bash
python main.py
```

### 本地 Web UI Lite

V1.10 新增可选 Web 控制台。它不会删除或替代 CLI；CLI 仍通过 `python main.py` 使用。Web 后端同样复用现有 `AgentSession` 和 Agent Loop，不重新实现一套执行器。

启动后端：

```powershell
python -m uvicorn web.backend.app:app --reload --host 127.0.0.1 --port 8000
```

启动前端：

```powershell
cd web/frontend
npm install
npm run dev
```

浏览器打开 `http://127.0.0.1:5173`。Vite dev server 会把 `/api` 代理到 `http://127.0.0.1:8000`。后端 CORS 仅允许 `http://localhost:5173` 和 `http://127.0.0.1:5173`。

Web UI 当前是本地单用户、单任务串行控制台：`GET /api/task` 轮询状态，不使用 WebSocket/SSE；当任务处于 `running` 或 `waiting_approval` 时，新的 `POST /api/task` 会返回 busy。Web memory 面板只做手动增删查，不会自动注入 Agent prompt。

Web 写入确认不会绕过现有安全边界：Agent 请求 `write_file`、`edit_file` 或 `apply_patch` 时，后端 approval callback 会把状态切到 `waiting_approval` 并阻塞等待 `/api/approval`。前端只能允许或拒绝 callback；它不会直接调用写入工具。允许后 Agent 才继续执行工具，拒绝后工具不执行。

示例任务：

```text
请检查 demo_workspace 项目，修复测试不通过的问题，并说明你修改了什么。
```

### 会话命令

| 命令 | 说明 |
| --- | --- |
| `/help` | 显示命令帮助 |
| `/history` | 显示 user/assistant 的简短历史，不显示工具输出 |
| `/trace` | 显示最近一次任务的简短运行轨迹 |
| `/report` | 生成最近一次任务的 Markdown 报告 |
| `/context` | 显示当前会话上下文概览 |
| `/context-detail` | 显示最近一次上下文裁剪详情 |
| `/changes` | 显示最近一次 Agent 修改的文件，不显示文件内容 |
| `/rollback` | 确认后回滚当前会话最近一次 Agent 修改 |
| `/memory` | 列出长期记忆 |
| `/remember <内容>` | 手动保存一条长期记忆 |
| `/search-memory <关键词>` | 关键词搜索长期记忆 |
| `/semantic-memory <问题>` | 语义搜索长期记忆，返回相似度分数 |
| `/forget <id>` | 删除指定长期记忆 |
| `/forget-all` | 确认后清空全部长期记忆 |
| `/clear` | 清空当前会话，只保留 system prompt；不会清空长期记忆 |
| `/new` | 创建新的 `AgentSession`；不会清空长期记忆 |
| `/exit`、`/quit` | 退出程序 |

## 长期记忆

V1.8 新增 `LongTermMemory`，默认把手动保存的记忆写入 `.memory/memories.json`。V1.9 在此基础上新增 `VectorMemory`，为新记忆保存离线生成的 `embedding` 和 `embedding_model`。`.memory/` 已加入 `.gitignore`，避免把个人长期记忆提交到仓库。

长期记忆只在用户明确使用 `/remember` 时写入；不会自动保存 trace、report、messages、文件内容、patch、pytest 输出或 git diff，也不会自动注入 Agent prompt。它只用于手动管理和查询：

```text
/remember demo_workspace 的演示 bug 是 add 函数用了减法
/memory
/search-memory demo_workspace
/semantic-memory 加法函数问题
/forget mem_xxxxxxxx
/forget-all
```

为降低误存敏感信息的风险，`LongTermMemory` 会对 `api_key`、`apikey`、`token`、`access_token`、`secret`、`password`、`authorization`、`OPENAI_API_KEY`、`CNB_TOKEN` 等字段脱敏为 `<redacted>`，并把超长记忆截断为最多 1200 字符。JSON 文件损坏时会返回清晰错误，不会静默覆盖用户数据。

`/search-memory` 是关键词搜索；`/semantic-memory` 是语义搜索，会返回 memory id、文本和 similarity score。V1.9 使用离线 `HashEmbeddingProvider`，同一文本生成稳定向量，并内置少量中英同义归一规则，便于课堂演示“add 函数”和“加法函数问题”的匹配。本版本不接真实 embedding API、不需要 API Key、不引入 FAISS、Chroma、Milvus、Qdrant、Pinecone 等专业向量库，也不引入数据库。

## 修改确认与回滚

当 Agent 准备调用 `write_file`、`edit_file` 或 `apply_patch` 时，CLI 会展示工具名称和参数形式的修改计划。输入 `yes` 或 `y` 后才会执行；输入 `no` 或 `n` 会取消修改。

`/changes` 只列出最近一次修改集中的路径和状态，不输出原始内容。`/rollback` 会先展示修改集并再次要求 yes/no；确认后恢复已有文件内容或删除本轮新建文件。回滚使用现有路径安全校验，不调用 `git reset`、`git checkout` 或 `git clean`。

## 上下文、轨迹与报告

`/trace` 和 `/report` 只展示最近一次 `AgentSession.ask()` 的执行信息，包括工具调用、写入确认、测试摘要、修改文件和最终回答；不会持久化到磁盘。

ContextManager 已支持真实 token 预算裁剪、模板式 summary message 和上下文观测命令。V1.4-A 是真实 token 预算裁剪，V1.4-B 是历史会话摘要 summary message，V1.4-C 是 `/context` 与 `/context-detail` 可观测性。

## 工具列表

| 工具 | 用途 | 需要确认 |
| --- | --- | --- |
| `list_dir` | 列出目录，隐藏敏感项目 | 否 |
| `read_file` | 读取 UTF-8 文本并限制返回长度 | 否 |
| `write_file` | 写入文本并按需创建父目录 | 是 |
| `edit_file` | 对文件执行精确字符串替换 | 是 |
| `apply_patch` | 对单个文本文件应用 unified diff 风格补丁 | 是 |
| `bash` | 在白名单内运行 pytest 或 py_compile | 否 |
| `git_status` | 只读查看当前工作区 Git 状态 | 否 |
| `git_diff` | 只读查看相对 HEAD 的全部或指定路径差异 | 否 |

## 评测集

V1.5 新增可重复运行的离线评测集：

```powershell
.\.venv\Scripts\python.exe scripts\run_evals.py
```

评测使用 `ScriptedLLM` 返回预设 assistant 消息和 tool_calls，不调用真实 LLM API，不需要 API Key。每个 eval case 都创建独立临时 workspace，不污染项目目录。

## CI 自动测试

V1.6 在 `.cnb.yml` 中新增 `main: push` CI pipeline。每次推送到 `main` 后，CNB 会运行：

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py trace.py coding_tools/git_tools.py coding_tools/patch_tools.py
python -m py_compile scripts/run_evals.py
python -m py_compile web/backend/app.py web/backend/schemas.py web/backend/web_session.py
cd web/frontend && npm install && npm run build
```

CI 不依赖真实 API Key，不调用真实 LLM。

## 演示与答辩流程

V1.7 新增完整课堂演示材料，详见 [docs/demo-script.md](docs/demo-script.md)。

演示前检查资产：

```bash
python scripts/demo_check.py
```

演示流程会覆盖写入确认 yes/no、`/changes`、`/trace`、`/report`、`/context`、`/context-detail`、离线评测和 CI 自动测试说明。`demo_workspace/calculator.py` 中故意保留 `add(a, b)` 的减法 bug，用于现场让 Agent 修复；不要提前提交修复结果。

常用演示命令：

```bash
python main.py
python scripts/demo_check.py
python scripts/run_evals.py
```

## 安全限制

- 文件路径必须是工作区内的相对路径。
- 文件工具拒绝 `.env`、`.git`、`.venv`、`__pycache__`、`.pytest_cache` 等敏感路径。
- `bash` 使用 `shell=False`，只允许 `python -m pytest ...` 和 `python -m py_compile ...`。
- Git 工具固定使用 `shell=False`，只提供 `status` 和 `diff`；不能提交、回滚、切换分支或推送。
- `git_diff(path)` 复用工作区路径校验，输出最多 12000 字符。
- `apply_patch` 仅支持单文件 UTF-8 文本补丁，最大 20000 字符；不支持多文件 patch、rename、delete 或 binary patch。
- 手动回滚使用会话内文件快照和相同的路径安全校验，不调用任何 Git 写入命令。
- Web UI 不直接执行写入工具，只通过 Agent approval callback 继续或拒绝写入；不会自动 commit、tag 或 push。

这些限制适合课程演示，不等同于操作系统级沙箱。不要将该程序直接用于不可信代码或生产环境。

## 当前不足与改进方向

- V1.9 向量记忆是离线 HashEmbedding 基础版，不会自动参与 Agent prompt。
- 后续可探索真实 embedding API、专业向量库或更细粒度的记忆注入策略。
- `apply_patch` 当前是基础版单文件行级补丁，可继续升级为更完整的 unified diff 解析能力。
- 写入审批目前按单次工具调用确认，可升级为更精细的差异预览或批量审批。
- V1.10 Web UI 使用轮询刷新 Trace/状态；实时流式 Trace、WebSocket 或 SSE 放到 V1.11 之后考虑。
- 后续可迁移到 Responses API，或增强 Web UI 的实时轨迹展示。
