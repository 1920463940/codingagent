# Mini Coding Agent 答辩提纲

## 项目背景

本项目实现轻量级 Coding Agent，用于演示 LLM 如何通过 Tool Calling 使用外部工具，并通过 Agent Loop 完成代码分析、修改和测试。

## 一句话架构

```text
Agent = LLM + Tools + Loop
```

模型负责决定下一步，ToolRegistry 负责把 Python 函数描述成工具并路由调用，Agent Loop 负责把工具结果送回模型，直至得到最终回答。

## 课程知识对应

- Function Calling：模型通过 `tool_calls` 选择函数并生成 JSON 参数。
- ToolRegistry：通过类型标注自动生成 JSON Schema。
- Agent Loop：重复“模型决策—工具执行—观察结果”。
- ReAct：Agent 根据 pytest 输出继续分析和修改。
- Reflection：最终回答总结改动原因、文件和测试结果。

## 演示流程

1. 展示 `workspace_bug_demo` 的失败测试。
2. 启动 `main.py` 并输入修复任务。
3. 展示 Agent 依次调用目录、读取、编辑和测试工具。
4. 展示两项 pytest 均通过及最终总结。
5. 用 `git diff` 展示唯一代码修改。

## 安全设计

- 所有文件路径先规范化，再验证仍位于工作区。
- 敏感目录和配置文件显式拒绝。
- 命令工具使用参数数组与 `shell=False`。
- 只允许 pytest 和 py_compile，且 pytest 选项采用白名单。

## 不足与后续方向

字符串替换、进程内 Memory 和消息数量裁剪都是教学版实现。后续可以加入 AST 编辑、Git diff、持久化记忆、token 预算、人工审批、沙箱隔离和 Responses API。

