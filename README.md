# Mini Coding Agent

一个用于课程演示的多轮本地代码助手。项目通过 **LLM + ToolRegistry + Agent Loop + AgentSession** 展示模型如何持续理解对话、查看项目、读取代码、修改文件、运行测试，并根据工具结果继续工作。项目兼容课程 `exercises/_env.py` 配置模式，可在本地或 CNB 环境运行。

当前版本为 **V1.7**：新增课堂演示脚本、答辩流程和 `demo_workspace` 示例工程，方便稳定复现核心能力展示。

## 版本里程碑

| 版本 | 能力 |
| --- | --- |
| V1.1-A | `AgentSession` 保存多轮会话 |
| V1.1-B | CLI 连续对话及 `/history`、`/clear`、`/new` 等命令 |
| V1.1-C | ContextManager 滑动窗口，完整保留 tool_calls/tool result |
| V1.2-A | 只读 `git_status` / `git_diff` 工具 |
| V1.2-B | `write_file` / `edit_file` 执行前展示计划并等待用户确认 |
| V1.2-C | 记录最近一次修改集，支持 `/changes`、确认式 `/rollback` 和 pytest 失败提示 |
| V1.2-D | 新增单文件文本 `apply_patch` 补丁级编辑，并接入写入确认、修改记录和手动回滚 |
| V1.3-A | 新增 `/trace` 和 `/report`，展示最近一次任务的执行过程与 Markdown 报告 |
| V1.4-A | ContextManager 从基础消息滑动窗口升级为真实 token 预算裁剪 |
| V1.4-B | 超出 token budget 时生成安全的历史摘要 summary message，不调用真实 LLM |
| V1.4-C | 新增 `/context` 和 `/context-detail`，展示上下文 token 预算、summary 和裁剪详情 |
| V1.5 | 新增离线 eval 评测集，覆盖修 bug、拒绝写入、patch 恢复、pytest 失败续修和上下文观测 |
| V1.6 | 新增 CNB CI 自动测试，push 后运行 pytest、离线 eval 和 py_compile |
| V1.7 | 新增课堂演示脚本、答辩流程、demo_workspace 和 demo_check |

## 系统架构

```text
User
  ↓
AgentSession.ask()
  ↓
ContextManager.compress()
  ↓
Agent.run_messages()
  ↓
LLMClient.chat() ──→ 无 tool_calls ──→ 最终回答
  ↓ 有 tool_calls
写入工具？
  ├─ 否 ───────────────→ ToolRegistry.invoke()
  └─ 是 → 展示计划
           ├─ no  ─────→ 取消写入并记录结果
           └─ yes ─────→ ChangeTracker 记录原始状态
                              ↓
                         ToolRegistry.invoke()
  ↓
coding_tools
  ↓
工具结果追加到 messages
  └──────────────────────────────→ 下一轮
```

## 核心模块

- `_env.py`：课程共用的本地/CNB 环境配置、OpenAI 兼容客户端和流式响应聚合。
- `llm.py`：通过 `_env.py` 封装课程 LLM 调用，并保留简单 token 估算。
- `tools.py`：注册 Python 函数，生成课程兼容或 strict 增强的 OpenAI function schema，并执行工具。
- `agent.py`：循环处理模型回复、工具参数、工具结果、写入审批和最大迭代次数。
- `session.py`：保存当前进程内的多轮消息，让后续问题复用历史上下文。
- `context.py`：基于 token budget 裁剪多轮消息，生成安全的历史摘要，并将 tool_calls 与对应 tool result 作为完整组保留。
- `changes.py`：保存当前会话最近一次 Agent 修改集，并使用工作区路径校验执行手动回滚。
- `memory.py`：提供轻量级内存记录和大小写不敏感的关键词搜索。
- `coding_tools/`：安全的目录、读取、写入、替换和测试命令工具。
- `main.py`：组装依赖并提供交互式命令行入口。

## 安装

需要 Python 3.10 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

将示例配置复制为本地配置：

```powershell
Copy-Item .env.example .env
```

编辑 `.env`，配置本地 OpenAI 兼容服务：

```env
API_KEY=your_api_key_here
BASE_URL=https://your-openai-compatible-endpoint/v1
MODEL_ID=glm-5.0
LLM_TIMEOUT=60
```

其中 `API_KEY`、`BASE_URL`、`MODEL_ID` 可按实际服务调整；`MODEL_ID` 未设置时默认使用 `glm-5.0`。不要提交 `.env`。

在 CNB 环境中，如果没有显式配置 `BASE_URL` 和 `API_KEY`，`_env.py` 会自动使用：

```text
CNB_API_ENDPOINT
CNB_REPO_SLUG
CNB_TOKEN
```

`CNB_API_ENDPOINT` 与 `CNB_REPO_SLUG` 会拼接为课程 AI IDE 接口地址，`CNB_TOKEN` 用作 API Key。本地变量优先于 CNB 自动变量。

仓库中的 `.cnb.yml` 使用 CNB 官方 Python 3.12 开发环境。首次进入「云原生开发」时会自动创建虚拟环境并安装 `requirements.txt`；进入 WebIDE 后执行 `source .venv/bin/activate` 即可。

## 运行

请从项目根目录启动：

```powershell
.\.venv\Scripts\python.exe main.py
```

输入：

```text
请检查 workspace_bug_demo 项目，修复测试不通过的问题，并说明你修改了什么。
```

同一进程中可以继续追问：

```text
再为刚才修改的函数补充一个边界测试。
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
| `/changes` | 显示当前会话最近一次 Agent 修改的文件，不显示文件内容 |
| `/rollback` | 确认后回滚当前会话最近一次 Agent 修改 |
| `/clear` | 清空当前会话，只保留 system prompt |
| `/new` | 创建一个新的 AgentSession |
| `/exit`、`/quit` | 退出程序 |

会话历史和任务轨迹只保存在当前 Python 进程中；退出程序后不会持久化。
`/trace` 与 `/report` 只展示最近一次 `AgentSession.ask()` 的简短执行信息，包括工具调用、写入确认、测试摘要、修改文件和最终回答；不会写入磁盘，也不会打印完整工具结果、完整 patch/content、Token 或 API Key。

V1.1-C 引入了基础上下文滑动窗口；V1.4-A 将其升级为真实 token 预算裁剪；V1.4-B 在旧消息被裁剪时增加模板生成的 summary message。CLI 默认最多向模型保留约 8000 token 的上下文。裁剪只发生在新用户消息加入后、Agent Loop 开始前，因此当前任务执行中的工具调用链不会被中途裁剪。system message 和最新 user message 始终保留；无法完整容纳的 tool_calls/tool result 组会被整体丢弃。

summary message 使用确定性模板生成，不调用真实 LLM。它只保留用户历史目标、关键工具、相关文件路径、写入确认、测试结果和最近回答的短摘要；不会保存完整文件内容、完整 patch、超长 pytest 输出或 git diff，并会对 API Key、Token、Password、Authorization 等敏感字段替换为 `<redacted>`。summary 本身也计入 token budget；如果预算太小，会优先丢弃 summary，但不会丢弃 system message 和最新 user message。

V1.4-C 只增加上下文管理可观测性，不改变 token 裁剪策略、summary 生成策略或工具安全边界。`/context` 展示当前 messages 数、估算 token 数、预算、是否超预算、是否存在 summary、system/latest user 状态和 token 估算方式；`/context-detail` 展示最近一次裁剪前后消息数/token 数、被裁掉消息数、summary 是否生成/保留、tool_call 链是否完整和丢弃的 tool_call 组数量。如果当前会话尚未发生裁剪，会返回清晰提示。这两个命令只输出统计信息，不打印完整文件内容、patch、tool result、pytest 输出、git diff、Token 或 `.env` 内容。

### 修改确认

当 Agent 准备调用 `write_file`、`edit_file` 或 `apply_patch` 时，CLI 会展示工具名称和参数形式的修改计划。输入 `yes` 或 `y` 后才会执行；输入 `no` 或 `n` 会取消修改并立即返回取消说明。未配置审批回调或确认过程异常时默认拒绝写入。

`list_dir`、`read_file`、白名单内的 `bash`、`git_status` 和 `git_diff` 是只读或受限执行工具，不触发修改确认。审批结果会写入对应的 tool result，保留在当前 `AgentSession.messages` 中，并与 assistant tool_calls 组成合法、完整的工具调用链。

### 修改记录与手动回滚

每次 `AgentSession.ask()` 是一个修改记录单元。用户批准 `write_file`、`edit_file` 或 `apply_patch` 后，Agent 会在工具真正执行前记录文件状态：

- 已存在文件保存第一次修改前的 UTF-8 内容。
- 原本不存在的文件标记为新建文件。
- 同一任务多次修改同一文件时只保存第一份快照。
- 没有产生实际文件变化的任务不会覆盖上一份有效修改记录。

`/changes` 只列出最近一次修改集中的路径和“修改/新建”状态，不输出原始内容。`/rollback` 会先展示该修改集并再次要求 yes/no；确认后恢复已有文件内容、删除本轮新建文件。回滚再次使用与文件工具相同的路径安全校验，不调用 `git reset`、`git checkout` 或 `git clean`。记录仅存在于当前会话，`/clear`、`/new` 或退出程序都会清除。

pytest 失败时，工具结果会提示用户可以继续修复、使用 `/changes` 查看修改，或手动执行 `/rollback`；程序不会自动回滚。

预期流程：

1. Agent 用 `list_dir` 查看演示项目。
2. 用 `read_file` 读取源码和测试。
3. 准备调用 `edit_file` 时展示修改计划。
4. 用户输入 `yes` 后，将错误的减法实现改为加法。
5. 用 `bash` 执行 pytest。
6. 如果测试失败，继续修复，或用 `/changes` 查看修改、用 `/rollback` 手动回滚。
7. 用 `git_status` / `git_diff` 审查实际改动。
8. 测试通过后总结修改和结果。

演示会修改 `workspace_bug_demo/calculator.py`。再次演示前可恢复仓库中的初始 bug：

```powershell
git checkout -- workspace_bug_demo/calculator.py
```

修复结果只用于现场演示，不应提交；仓库始终保留带 bug 的初始版本。

## Tool schema 模式

`ToolRegistry.to_schemas()` 默认使用课程兼容模式：

- 没有默认值的参数进入 `required`。
- 有默认值的参数不进入 `required`。
- 不默认开启 `strict: true`。

需要更可靠的参数约束时，可以调用 `ToolRegistry.to_schemas(strict=True)`。增强模式会设置 `strict: true` 和 `additionalProperties: false`，并把所有 properties 字段放入 `required`；带 Python 默认值的字段允许传入 `null`，调用时会回落到函数默认值。Strict mode 是 OpenAI 官方推荐的可靠工具调用方式，但本课程测试默认使用 `strict=False`，以保持课程骨架兼容。

## 工具列表

| 工具 | 用途 | 需要确认 |
| --- | --- | --- |
| `list_dir` | 列出目录，隐藏敏感项目 | 否 |
| `read_file` | 读取 UTF-8 文本并限制返回长度 | 否 |
| `write_file` | 写入文本并按需创建父目录 | 是 |
| `edit_file` | 对文件执行精确字符串替换 | 是 |
| `apply_patch` | 对单个文本文件应用 unified diff 风格补丁 | 是 |
| `bash` | 在白名单内运行 pytest 或 py_compile | 否 |
| `git_status` | 只读查看当前工作区的简短 Git 状态 | 否 |
| `git_diff` | 只读查看相对 HEAD 的全部或指定路径差异 | 否 |

## 评测集

V1.5 新增可重复运行的离线评测集：

```powershell
.\.venv\Scripts\python.exe scripts\run_evals.py
```

评测使用 `ScriptedLLM` 返回预设 assistant 消息和 tool_calls，不调用真实 LLM API，不需要 API Key。每个 eval case 都会创建独立临时 workspace，并通过现有路径安全校验运行真实工具，不污染项目目录。

当前 eval cases 覆盖：

- `simple_bug_fix`
- `multi_file_read_single_file_edit`
- `write_rejected_continue`
- `patch_fail_recover`
- `pytest_fail_then_fix`
- `summary_context_observability`

成功时每个 case 输出 `PASS` 并返回退出码 0；失败时输出失败 case、原因和已执行步骤，并返回非 0。

## CI 自动测试

V1.6 在 `.cnb.yml` 中新增 `main: push` CI pipeline。每次推送到 `main` 后，CNB 会自动创建虚拟环境、安装 `requirements.txt`，并运行：

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py trace.py coding_tools/git_tools.py coding_tools/patch_tools.py
python -m py_compile scripts/run_evals.py
```

CI 使用 Fake/Mock/ScriptedLLM，不调用真实 LLM API，不需要 API Key，也不依赖 `.env`。更多说明见 [docs/ci.md](docs/ci.md)。

## 演示与答辩流程

V1.7 新增完整课堂演示材料，详见 [docs/demo-script.md](docs/demo-script.md)。

演示前检查资产：

```bash
python scripts/demo_check.py
```

启动交互式 Agent：

```bash
python main.py
```

演示任务建议输入：

```text
请检查 demo_workspace 项目，修复测试不通过的问题，并说明你修改了什么。
```

演示流程会覆盖写入确认 yes/no、`/changes`、`/trace`、`/report`、`/context`、`/context-detail`、离线评测和 CI 自动测试说明。`demo_workspace/calculator.py` 中故意保留 `add(a, b)` 的减法 bug，用于现场让 Agent 修复；不要提前提交修复结果。

也可以运行离线评测作为稳定性展示：

```bash
python scripts/run_evals.py
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
.\.venv\Scripts\python.exe scripts\run_evals.py
.\.venv\Scripts\python.exe scripts\demo_check.py
.\.venv\Scripts\python.exe -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py trace.py
.\.venv\Scripts\python.exe -m py_compile coding_tools/git_tools.py
.\.venv\Scripts\python.exe -m py_compile coding_tools/patch_tools.py
.\.venv\Scripts\python.exe -m py_compile scripts/run_evals.py
.\.venv\Scripts\python.exe -m py_compile scripts/demo_check.py
.\.venv\Scripts\python.exe -m pytest workspace_bug_demo -v
```

最后一条命令在 Agent 修复前应有一项失败，确认并修复后应有两项通过。单元测试使用 Fake/Mock LLM，`tests/test_integration.py` 使用脚本化假模型离线验证包含写入确认的完整修复循环，均不需要真实 API Key。`tests/test_changes.py` 离线验证修改快照、手动回滚、路径安全和 pytest 失败提示。`scripts/run_evals.py` 负责更高层的稳定性基准。Git 工具测试会在临时仓库中配置仓库级测试身份，不依赖开发机或 CNB 的全局 Git 配置。

## 安全限制

- 文件路径必须是工作区内的相对路径。
- 解析后的路径不得逃逸工作区，符号链接指向工作区外也会被拒绝。
- `.env`、`.git`、`.venv`、`__pycache__`、`.pytest_cache` 不可由 Agent 访问。
- `bash` 不启动 shell，仅接受 `python -m pytest` 和 `python -m py_compile`。
- pytest 参数采用白名单，命令连接、管道和重定向均会被拒绝。
- Git 工具固定使用 `shell=False`，只提供 `status` 和 `diff`；不能提交、回滚、切换分支或推送。
- `git_diff(path)` 复用工作区路径校验，输出最多 12000 字符。
- `apply_patch` 仅支持单文件 UTF-8 文本补丁，最大 20000 字符；不支持多文件 patch、rename、delete 或 binary patch。
- 手动回滚使用会话内文件快照和相同的路径安全校验，不调用任何 Git 写入命令。

这些限制适合课程演示，不等同于操作系统级沙箱。不要将该程序直接用于不可信代码或生产环境。

## 当前不足与改进方向

- `apply_patch` 当前是基础版单文件行级补丁，可继续升级为更完整的 unified diff 解析能力。
- Memory 仅在进程内关键词搜索，可升级为持久化或向量检索。
- ContextManager 已支持真实 token 预算裁剪、模板式 summary message 和上下文观测命令；后续可继续优化摘要质量或增加可配置预算。
- 写入审批目前按单次工具调用确认，可升级为更精细的差异预览或批量审批。
- 可增加执行隔离、重试与 Reflection 审查。
- 后续可迁移到 Responses API，或增加 Web UI 和执行轨迹展示。
