# Mini Coding Agent 演示脚本与答辩流程

## V1.8 可选展示：长期记忆

长期记忆不是主演示流程的必要步骤，可以在时间允许时作为补充展示。V1.8 使用 JSON 文件 `.memory/memories.json` 持久化用户手动保存的记忆，默认不会把记忆自动注入 Agent prompt，也不会自动保存 trace、report、messages、完整文件内容、patch、pytest 输出或 git diff。

可选输入：

```text
/remember demo_workspace 的演示 bug 是 add 函数用了减法
/memory
/search-memory demo_workspace
/forget mem_xxxxxxxx
/forget-all
```

预期讲解：

- `/remember` 只有在用户明确输入时才写入长期记忆。
- `/memory` 和 `/search-memory` 只用于手动查看和检索。
- `/forget-all` 会要求 yes/no 确认，输入 no 不会清空。
- `.memory/` 已加入 `.gitignore`，不会提交到仓库。
- 敏感字段会被替换为 `<redacted>`，超长内容会被截断。
- V1.9 才考虑向量库 / VectorMemory。

## V1.9 可选展示：VectorMemory 与语义搜索

V1.9 在 JSON 长期记忆上增加离线 `HashEmbeddingProvider` 和 `VectorMemory`。它不会调用真实 embedding API，不需要 API Key，也不会把长期记忆自动注入 Agent prompt。

可选输入：

```text
/remember 修复 demo_workspace/calculator.py 的 add 函数错误
/semantic-memory 加法函数问题
```

预期结果：

- `/semantic-memory` 返回相关记忆的 memory id、文本和 similarity score。
- 虽然查询里没有直接写 `add`，也能通过“加法函数问题”和“add 函数错误”的离线语义规则找到相关记忆。
- `/search-memory` 仍然是关键词搜索，`/semantic-memory` 才是语义搜索。

## V1.10 可选展示：本地 Web UI Lite

Web UI 不是主演示流程的必要步骤，可以在 CLI 演示完成后作为补充展示。它复用同一个 `AgentSession`/Agent Loop 设计，不替代 CLI，也不绕过写入确认。

启动后端：

```bash
python -m uvicorn web.backend.app:app --reload --host 127.0.0.1 --port 8000
```

启动前端：

```bash
cd web/frontend
npm install
npm run dev
```

浏览器打开 `http://127.0.0.1:5173`。可展示：

- 左栏任务状态：`idle`、`running`、`waiting_approval`、`completed`、`failed`。
- 中栏任务输入和 Agent 最终输出。
- 右栏 Trace、Changes、Context、Memory tabs。
- 当 Agent 准备执行 `write_file`、`edit_file` 或 `apply_patch` 时，前端显示确认弹窗；允许后才继续执行，拒绝后工具不执行。
- Memory 面板支持列表、添加、关键词搜索、语义搜索和删除；它不会自动注入 Agent prompt。
- 当前版本只用轮询，不演示 WebSocket/SSE；实时流式 Trace 留到 V1.11。

## 项目一句话介绍

Mini Coding Agent 是一个课程演示用的本地代码助手，用 `LLM + ToolRegistry + Agent Loop + AgentSession` 串起读代码、改代码、运行测试、记录轨迹、上下文裁剪、离线评测和 CI 自动测试。

## 当前版本能力概览

- 多轮对话：`AgentSession` 保存上下文，支持连续追问。
- 安全工具：`list_dir`、`read_file`、`write_file`、`edit_file`、`apply_patch`、`bash`、`git_status`、`git_diff`。
- 写入确认：`write_file`、`edit_file`、`apply_patch` 执行前必须 yes/no 确认。
- 修改记录与回滚：`/changes` 查看最近修改，`/rollback` 手动回滚。
- 运行轨迹：`/trace` 查看最近一次任务过程，`/report` 生成 Markdown 报告。
- 上下文管理：token budget 裁剪、summary message、`/context` 和 `/context-detail`。
- Web UI Lite：FastAPI + React 三栏本地控制台，保留写入确认和单任务串行执行。
- 稳定性保障：`scripts/run_evals.py` 离线评测集与 CNB CI 自动测试。

## 演示前准备

1. 确认依赖已安装：

   ```bash
   python -m pip install -r requirements.txt
   ```

2. 确认演示资产完整：

   ```bash
   python scripts/demo_check.py
   ```

   预期看到：

   ```text
   PASS demo_check
   ```

3. 确认离线评测通过：

   ```bash
   python scripts/run_evals.py
   ```

   预期看到 6 个 eval case 全部 `PASS`。

4. 确认 `demo_workspace/calculator.py` 保持故意 bug：

   ```python
   def add(a, b):
       return a - b
   ```

   这个 bug 不要提前修掉，它用于现场演示 Agent 修复。

## 演示步骤

### 步骤 1：启动 CLI

输入：

```bash
python main.py
```

预期结果：

- 看到 Mini Coding Agent 启动提示。
- 进入 `任务>` 交互输入。

### 步骤 2：让 Agent 检查并修复 demo bug

在 `任务>` 输入：

```text
请检查 demo_workspace 项目，修复测试不通过的问题，并说明你修改了什么。
```

预期过程：

- Agent 会读取 `demo_workspace/calculator.py` 和 `demo_workspace/tests/test_calculator.py`。
- Agent 识别 `add(a, b)` 使用了错误的减法。
- Agent 准备调用 `edit_file` 或 `apply_patch`。

### 步骤 3：展示写入确认 no

第一次看到写入确认时，输入：

```text
no
```

预期结果：

- 工具不会执行。
- 文件保持 `return a - b`。
- Agent 返回“修改已取消”或类似说明。

讲解重点：写入确认可以避免 Agent 未经用户授权修改文件。

### 步骤 4：再次发起修复并确认 yes

再次输入：

```text
请继续修复 demo_workspace 中刚才的 add 函数问题。
```

这次写入确认时输入：

```text
yes
```

预期结果：

- Agent 执行写入工具。
- `demo_workspace/calculator.py` 中的 `return a - b` 被改为 `return a + b`。
- Agent 使用 `bash` 运行 pytest。
- 测试通过后给出总结。

### 步骤 5：查看最近修改

输入：

```text
/changes
```

预期结果：

- 显示最近一次 Agent 修改了 `demo_workspace/calculator.py`。
- 不输出完整文件内容。

### 步骤 6：查看运行轨迹

输入：

```text
/trace
```

预期结果：

- 显示最近一次任务的简短执行过程。
- 包含 LLM 轮次、工具调用、写入确认、测试结果和最终回答摘要。

### 步骤 7：生成任务报告

输入：

```text
/report
```

预期结果：

- 输出 Markdown 报告。
- 包含用户目标、执行过程、修改文件、测试结果、最终回答和可选操作。

### 步骤 8：查看上下文状态

输入：

```text
/context
```

预期结果：

- 显示当前 messages 数、估算 token 数、max token budget、是否存在 summary message、system/latest user 状态和 token 估算方式。

继续输入：

```text
/context-detail
```

预期结果：

- 如果已经发生裁剪，显示裁剪前后 token/messages、summary 是否生成/保留、tool_call 链是否完整。
- 如果尚未发生裁剪，显示“当前会话尚未发生上下文裁剪。”

### 步骤 9：运行离线评测

退出 CLI 后输入：

```bash
python scripts/run_evals.py
```

预期结果：

- `simple_bug_fix`
- `multi_file_read_single_file_edit`
- `write_rejected_continue`
- `patch_fail_recover`
- `pytest_fail_then_fix`
- `summary_context_observability`

全部输出 `PASS`。

### 步骤 10：说明 CI 自动测试

展示 `.cnb.yml` 或 `docs/ci.md`，说明 push 到 `main` 后 CI 会自动运行：

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py trace.py coding_tools/git_tools.py coding_tools/patch_tools.py
python -m py_compile scripts/run_evals.py
python -m py_compile web/backend/app.py web/backend/schemas.py web/backend/web_session.py
cd web/frontend && npm install && npm run build
```

预期讲解：

- CI 不依赖真实 API Key。
- 测试和 eval 使用 Fake/Mock/ScriptedLLM。
- 这保证每次提交后核心能力都能自动回归。

## 常见问题处理

- 如果 `python main.py` 提示缺少 API 配置：在 CNB WebIDE 中运行通常会使用课程平台变量；本地演示需要 `.env` 或环境变量。
- 如果第一次写入输入了 `no`：这是正常演示步骤，重新发起修复任务并输入 `yes` 即可。
- 如果 demo 已经被修复：执行 `git checkout -- demo_workspace/calculator.py` 恢复故意 bug。
- 如果 pytest 本地临时目录权限异常：可使用 `python -m pytest tests -v --basetemp ../pytest-tmp-demo -p no:cacheprovider`。
- 如果 CI 中 Git 测试失败：检查临时仓库是否正确禁用了 GPG 签名，不要依赖全局 Git 身份。

## 答辩讲解词

### Agent Loop 是什么

Agent Loop 是“模型思考—调用工具—读取工具结果—继续思考”的循环。模型不是一次性回答，而是可以根据工具结果逐步完成任务，例如先读文件，再修改代码，再运行测试，最后总结。

### Tool Calling 为什么需要

LLM 自身不能直接访问本地文件系统，也不能真正运行测试。Tool Calling 把模型的意图转换成受控函数调用，让它可以在安全边界内读取文件、编辑文件、运行 pytest、查看 git diff。

### 写入确认为什么重要

读文件是低风险操作，但写文件会改变用户项目。V1.2-B 加入写入前 yes/no 确认，确保用户明确授权后才执行 `write_file`、`edit_file` 或 `apply_patch`，避免 Agent 误改文件。

### rollback 为什么重要

即使有确认，修改也可能不符合预期。V1.2-C 在写入前记录原始状态，让用户可以用 `/changes` 查看修改，并用 `/rollback` 手动恢复最近一次 Agent 修改，不依赖 `git reset` 或 `git checkout`。

### trace/report 为什么重要

Agent 的执行过程如果不可见，用户很难信任结果。V1.3-A 的 `/trace` 和 `/report` 可以展示它调用了哪些工具、是否经过确认、测试是否通过、最终改了什么，适合调试和答辩展示。

### context/token budget/summary 为什么重要

多轮对话会让 messages 不断增长，超过模型上下文限制。V1.4-A 用 token budget 裁剪历史，V1.4-B 用 summary message 保留旧信息摘要，V1.4-C 用 `/context` 和 `/context-detail` 让上下文管理可观察。

### eval/CI 为什么重要

单次演示成功不代表系统稳定。V1.5 用离线 eval 验证关键能力，V1.6 把 pytest、eval 和 py_compile 接入 CI，让每次 push 后都能自动发现回归问题，而且不依赖真实模型 API。

## 项目亮点总结

- 教学结构清晰：`LLM + ToolRegistry + Agent Loop + AgentSession`。
- 工具边界明确：路径校验、bash 白名单、只读 Git 工具、写入确认。
- 可恢复：修改前记录原始状态，支持 `/changes` 和 `/rollback`。
- 可解释：支持 `/trace`、`/report`、`/context`、`/context-detail`。
- 可回归：离线 eval 和 CI 不依赖 API Key，适合课程验收。
- 可演示：`demo_workspace` 保留故意 bug，现场可稳定复现“发现问题—确认修改—测试通过—总结报告”的完整流程。
