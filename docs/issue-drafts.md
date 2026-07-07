# codingAgent Issue 补录与后续开发草稿

本文档记录需要在 CNB 仓库中补录或创建的 Issue 草稿。由于当前环境没有已登录的 CNB Issue 创建工具，以下内容可直接复制到 CNB Issue 页面。

## 历史 Issue 1：实现 V1.1 多轮代码助手

标题：

```text
实现 V1.1 多轮代码助手
```

正文：

```markdown
## 背景

Mini Coding Agent 第一版主要面向单轮任务执行。为了让它更像一个可持续协作的代码助手，需要支持多轮上下文，让用户可以在同一进程中继续追问、补充要求或基于上一次结果继续开发。

## 目标

实现 V1.1 多轮代码助手能力，让 CLI 启动后保持一个会话，并允许用户连续输入任务。

## 已完成内容

- 新增 `AgentSession`，保存当前进程内的多轮 messages。
- 初始化会话时自动包含 system prompt。
- 新增 `AgentSession.ask(user_input)`，每次追加用户输入并复用历史上下文。
- 保留 `Agent.run(user_input)` 旧接口。
- 新增或复用 `Agent.run_messages(messages)`，让单轮和多轮复用同一套 Agent Loop。
- 修改 `main.py`，启动后只创建一个 session，普通输入走 `session.ask()`。
- 支持 `/help`、`/history`、`/clear`、`/new`、`/exit`、`/quit`。
- `/history` 只显示 user/assistant 简短摘要，不打印完整 tool result。

## 关联版本 / tag

- `v1.1-a`
- `v1.1-b`

## 验收方式

- 运行 `python -m pytest tests -v`。
- 运行 `python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py`。
- 手动启动 `python main.py`，先询问一个文件内容，再追问“你刚才提到的第一个函数有什么问题？”，确认助手能引用上一轮上下文。
- 执行 `/history`，确认历史摘要正常显示。

## 说明

该 Issue 为历史功能补录，功能已完成。
```

关闭评论：

```text
该功能已完成并推送到 main，本 Issue 用于补录开发过程记录。
```

---

## 历史 Issue 2：实现 V1.1-C 上下文滑动窗口管理

标题：

```text
实现 V1.1-C 上下文滑动窗口管理
```

正文：

```markdown
## 背景

V1.1 已经支持多轮会话，但 messages 会随着对话不断增长。为了避免上下文无限膨胀，同时保持最近任务可用，需要接入 ContextManager 做滑动窗口裁剪。

## 目标

把已有 ContextManager 接入 AgentSession，采用“滑动窗口 + 工具调用链完整保留”的方式管理上下文。

## 已完成内容

- `AgentSession` 支持传入 `context_manager`。
- `main.py` 创建 AgentSession 时传入 ContextManager。
- 每次 `AgentSession.ask(user_input)` 追加 user message 后、调用 `agent.run_messages(messages)` 前执行上下文裁剪。
- system message 始终位于第一条并被保留。
- 最新 user message 始终保留。
- 最近若干条 user / assistant / tool 消息会被保留。
- 超过 `max_messages` 后裁掉旧消息。
- assistant 的 `tool_calls` 与对应 tool result 按组保留。
- 无法完整保留的 tool_calls / tool result 组会整体裁掉，避免生成非法 OpenAI messages。
- 不做摘要记忆、向量记忆或长期持久化记忆。

## 关联版本 / tag

- `v1.1-c`

## 验收方式

- 运行 `python -m pytest tests -v`。
- 运行 `python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py`。
- 检查测试覆盖 system message 保留、最新 user message 保留、旧消息裁剪、普通多轮裁剪、tool_calls 和 tool result 不被拆散。
- 手动进行多轮对话，确认最近上下文可继续使用，且 `/history` 行为不变。

## 说明

该 Issue 为历史功能补录，功能已完成。
```

关闭评论：

```text
该功能已完成并推送到 main，本 Issue 用于补录开发过程记录。
```

---

## 历史 Issue 3：实现 V1.2-A 只读 Git 工具

标题：

```text
实现 V1.2-A 只读 Git 工具
```

正文：

```markdown
## 背景

Agent 修改文件后，需要能查看当前工作区状态和 diff，方便最终总结和用户审查。但为了保持安全边界，Git 工具只能提供只读能力。

## 目标

新增只读 Git 工具 `git_status` 和 `git_diff`，让 Agent 可以查看自己改了哪些文件、具体改了什么。

## 已完成内容

- 新增 `coding_tools/git_tools.py`。
- 实现 `git_status() -> str`。
- 实现 `git_diff(path: str | None = None) -> str`。
- `subprocess` 使用 `shell=False`。
- 不实现 `git commit`、`git reset`、`git checkout`、`git push`。
- `git_diff(path)` 复用路径安全校验，阻止 `../` 逃逸和工作区外访问。
- `git_diff` 输出限制最大长度，超过后截断并提示。
- 在 `main.py` 中注册 `git_status` 和 `git_diff`。
- 添加离线测试，不依赖真实 LLM。

## 关联版本 / tag

- `v1.2-a`

## 验收方式

- 运行 `python -m pytest tests/test_git_tools.py -v`。
- 运行 `python -m pytest tests -v`。
- 运行 `python -m py_compile coding_tools/git_tools.py`。
- 手动修改一个文件后，在 Agent 中请求查看 git 状态和 diff，确认只读工具能返回当前改动。

## 说明

该 Issue 为历史功能补录，功能已完成。
```

关闭评论：

```text
该功能已完成并推送到 main，本 Issue 用于补录开发过程记录。
```

---

## 历史 Issue 4：实现 V1.2-B 写入前确认机制

标题：

```text
实现 V1.2-B 写入前确认机制
```

正文：

```markdown
## 背景

在 Agent 可以修改文件后，需要避免模型直接写入造成不可预期变化。写入类工具执行前应先向用户展示计划，并由用户明确确认。

## 目标

当 Agent 准备执行会修改文件的工具时，先向用户展示修改计划。用户确认 yes 后才允许执行写入类工具；用户输入 no 后取消修改。

## 已完成内容

- 对 `write_file` 和 `edit_file` 增加写入前确认机制。
- 只读工具不需要确认，包括 `list_dir`、`read_file`、白名单内 `bash`、`git_status`、`git_diff`。
- `main.py` 中通过命令行 yes/no 处理确认。
- 用户确认后，写入工具才真正执行。
- 用户拒绝后，不执行写入工具，并返回取消说明。
- 确认结果进入当前 session messages，便于后续上下文理解。
- 保持 `Agent.run(user_input)` 旧接口可用。
- 不改变多轮会话、ContextManager、git_status / git_diff 或 bash 白名单。
- 添加离线测试，使用 Fake LLM / Mock LLM 模拟 tool_calls。

## 关联版本 / tag

- `v1.2-b`

## 验收方式

- 运行 `python -m pytest tests -v`。
- 运行 `python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py`。
- 手动启动 `python main.py`，要求 Agent 修改文件，确认 CLI 先展示计划。
- 输入 `no`，确认文件没有被修改。
- 再次请求修改并输入 `yes`，确认文件被修改且后续测试可运行。

## 说明

该 Issue 为历史功能补录，功能已完成。
```

关闭评论：

```text
该功能已完成并推送到 main，本 Issue 用于补录开发过程记录。
```

---

## 历史 Issue 5：实现 V1.2-C 修改记录与手动回滚

标题：

```text
实现 V1.2-C 修改记录与手动回滚
```

正文：

```markdown
## 背景

V1.2-B 已经支持写入前确认，但用户确认修改后，如果结果不符合预期，需要有清晰的查看和手动回滚方式。测试失败时也需要给用户明确下一步选择。

## 目标

在执行 `write_file` / `edit_file` 前记录原始文件状态，支持 `/changes` 查看最近一次 Agent 修改，并支持 `/rollback` 手动回滚最近一次 Agent 修改。

## 已完成内容

- 新增修改记录能力，在 `write_file` / `edit_file` 执行前记录文件原始状态。
- 已存在文件记录原始内容。
- 原本不存在的文件记录为新建文件，回滚时删除。
- 同一任务内同一文件多次修改，只保留第一次修改前的原始内容。
- 新增 `/changes`，显示最近一次 Agent 修改了哪些文件，不打印完整文件内容。
- 新增 `/rollback`，用户确认后手动回滚最近一次 Agent 修改。
- 回滚复用现有路径安全校验，阻止 `../` 逃逸。
- 回滚只作用于当前会话记录的最近一次修改集。
- pytest 失败时提示用户可以继续修复、查看 `/changes` 或执行 `/rollback`。
- 不使用 `git reset`、`git checkout`、`git clean` 实现回滚。
- 保持 V1.1 多轮会话、V1.1-C 上下文管理、V1.2-A Git 工具和 V1.2-B 写入确认机制不变。
- 添加离线测试。

## 关联版本 / tag

- `v1.2-c`

## 验收方式

- 运行 `python -m pytest tests -v`。
- 运行 `python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py`。
- 运行 `python -m py_compile coding_tools/git_tools.py`。
- 手动启动 `python main.py`，让 Agent 修改文件后执行 `/changes`，确认能看到修改记录。
- 执行 `/rollback` 并确认 yes，确认已存在文件被恢复、新建文件被删除。
- 制造 pytest 失败，确认提示用户可以继续修复、查看 `/changes` 或 `/rollback`。

## 说明

该 Issue 为历史功能补录，功能已完成。
```

关闭评论：

```text
该功能已完成并推送到 main，本 Issue 用于补录开发过程记录。
```

---

## 未来 Issue：实现 V1.2-D：apply_patch 补丁级编辑

标题：

```text
实现 V1.2-D：apply_patch 补丁级编辑
```

正文：

```markdown
## 背景

当前 Mini Coding Agent 已经支持多轮会话、上下文滑动窗口、git_status / git_diff、写入前确认、修改记录和手动回滚。但当前文件修改主要依赖 edit_file 的字符串替换，复杂修改时不够稳定。

## 目标

新增 apply_patch 能力，让 Agent 可以用补丁方式修改代码，提高修改的可靠性和可审查性。

## 任务清单

* [ ] 新增 apply_patch 工具
* [ ] 支持补丁级代码修改
* [ ] 复用现有路径安全校验
* [ ] 禁止 ../ 路径逃逸
* [ ] 禁止访问 .env、.git、.venv 等敏感路径
* [ ] 接入 V1.2-B 写入前确认机制
* [ ] 接入 V1.2-C 修改记录与回滚机制
* [ ] 添加离线测试
* [ ] 更新 README

## 验收标准

* [ ] python -m pytest tests -v 全部通过
* [ ] py_compile 全部通过
* [ ] apply_patch 能正确修改目标文件
* [ ] 非法路径会被拒绝
* [ ] 写入前仍然需要用户确认
* [ ] /changes 能看到 apply_patch 修改记录
* [ ] /rollback 能回滚 apply_patch 修改
* [ ] 不影响已有 edit_file / write_file / git_diff 功能

## 限制

* 不做 Web UI
* 不做自动 git commit
* 不做 git reset / git checkout / git clean 回滚
* 不放宽 bash 白名单
* 不修改 coding_tools/safety.py 的安全边界
```

---

## Bug 修复 Issue 1：V1.4-B 测试 token 预算参数与 tiktoken 编码不兼容

标题：

```text
修复 V1.4-B 中 3 个 context 测试在安装 tiktoken 时失败
```

正文：

```markdown
## 背景

V1.4-B 新增了 `test_context.py` 中的 3 个 summary 相关测试。这些测试的 `max_tokens` 参数基于
fallback 编码（`chars/4` 粗估）设置，但在安装 `tiktoken` 的环境下，`cl100k_base` 精确编码会产
生与 fallback 不同的 token 计数，导致测试行为与预期不符：

| 测试 | 问题 |
| --- | --- |
| `test_recent_messages_are_preferred` | 重复字符 `"x"*80` 在 tiktoken 下被高效压缩（仅 ~40 tokens），`max_tokens=80` 时全部消息未超预算，不触发压缩 |
| `test_summary_message_is_generated_when_old_history_is_trimmed` | `max_tokens=80` 过小，summary message 本身已占 ~116 tokens，加上 system + latest 超出预算导致 summary 被丢弃 |
| `test_summary_keeps_recent_complete_tool_chain_intact` | `max_tokens=120` 时 tiktoken 下全部消息仅 105 tokens，不触发压缩 |

## 目标

调整 3 个测试的参数，使测试同时兼容 tiktoken 精确编码和 fallback 粗估编码。

## 已完成修复

- `test_recent_messages_are_preferred`：old 消息改为唯一词汇拼接（`"word ".join(...)`）避免
  tiktoken 压缩；`max_tokens` 80 → 150 以容纳 summary + 最近消息
- `test_summary_message_is_generated_when_old_history_is_trimmed`：`max_tokens` 80 → 120
  确保 summary 能容纳在预算内
- `test_summary_keeps_recent_complete_tool_chain_intact`：`max_tokens` 120 → 90
  确保 tiktoken 下也能触发压缩

## 关联版本 / tag

- `v1.4-b`

## 验收方式

- 运行 `python -m pytest tests/test_context.py -v`，19 项全部通过
- 在有 `tiktoken` 和无 `tiktoken` 环境下均验证通过

## 说明

该 Issue 为 V1.4-B 发布后的 Bug 修复，问题发现于安装 tiktoken 后运行 test_context.py 时。
```

关闭评论：

```text
已修复并推送。测试参数已调整为兼容 tiktoken 和 fallback 两种编码方式。
```

---

## Bug 修复 Issue 2：Git 工具测试因 CNB GPG 签名钩子失败

标题：

```text
修复 test_git_tools.py 和 test_patch_tools.py 在 CNB 环境中因 GPG commit 签名失败
```

正文：

```markdown
## 背景

CNB 开发环境在系统级 Git 配置（`/etc/gitconfig`）中强制开启了 commit GPG 签名：

```ini
[gpg]
    program = /usr/local/bin/cnb-gpgsign
[commit]
    gpgsign = true
```

Git 工具测试（`test_git_tools.py`）和 patch 工具测试（`test_patch_tools.py`）在
临时目录中创建测试 Git 仓库并执行 `git commit`。测试配置了本地 `user.name` 和
`user.email`（`Test User` / `test@example.com`），但这些凭据不被 CNB 签名服务认可，
导致 `git commit` 返回 403：

```text
error signing commit: error making request: 403 | Author is invalid
```

受影响的 7 个测试：

- `test_git_status_returns_current_repository_status`
- `test_git_diff_sees_worktree_changes`
- `test_git_diff_can_be_limited_to_a_safe_path`
- `test_git_diff_rejects_parent_directory_escape`
- `test_git_diff_rejects_sensitive_git_metadata`
- `test_git_diff_truncates_long_output`
- `test_git_diff_sees_apply_patch_changes`

## 目标

禁用测试仓库的 commit GPG 签名，使测试在任何环境下都能正常执行 `git commit`。

## 已完成修复

- `tests/test_git_tools.py` 的 `create_repository()`：新增 `git config commit.gpgsign false`，
  并将 `commit -m` 改为 `commit --no-gpg-sign -m`
- `tests/test_patch_tools.py` 的 `test_git_diff_sees_apply_patch_changes`：同上

## 关联版本 / tag

- `v1.4-b`

## 验收方式

- 运行 `python -m pytest tests/test_git_tools.py tests/test_patch_tools.py -v`，全部通过
- 运行 `python -m pytest tests/ -v`，108 项全部通过

## 说明

该 Issue 为 V1.4-B 发布后的 Bug 修复。测试代码本身正确设置了 `user.name` 和 `user.email`，
问题只出现在 CNB 开发环境中因全局 GPG 签名策略导致。
```

关闭评论：

```text
已修复并推送。测试仓库显式禁用 GPG 签名，同时保留 `--no-gpg-sign` 标志作为双重保障。
```
