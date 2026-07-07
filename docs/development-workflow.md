# Mini Coding Agent 开发流程规范

本文档用于规范 `codingAgent` 后续功能开发流程。从下一项功能开始，默认采用“先建 Issue，再开发，再提交，再关闭 Issue”的节奏，避免功能已经完成但缺少过程记录。

## 标准流程

1. 创建 Issue
   - 每个新功能、重要修复或阶段性增强都先创建 Issue。
   - Issue 中写清楚背景、目标、任务清单、验收标准和限制。

2. 基于 Issue 创建 feature 分支
   - 分支名建议包含版本号或 Issue 编号。
   - 示例：`feature/v1.2-d-apply-patch`。

3. 开发实现
   - 按 Issue 的任务清单逐项实现。
   - 不在无关功能中顺手扩大范围。
   - 不放宽已有安全边界，尤其是文件路径校验和 `bash` 白名单。

4. 本地测试
   - 至少运行：

     ```bash
     python -m pytest tests -v
     python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py
     python -m py_compile coding_tools/git_tools.py
     ```

   - 如果新增模块，需要把新模块加入 `py_compile` 检查。

5. 提交 commit
   - commit message 中关联 Issue 编号。
   - 推荐格式：

     ```text
     实现 V1.2-D apply_patch 补丁级编辑，关联 #issue编号
     ```

   - 修复类提交示例：

     ```text
     修复 Git 工具测试在 CNB 中失败的问题，关联 #issue编号
     ```

6. 推送代码
   - 推送 feature 分支或 main 分支，按当时协作方式决定。
   - 不提交 `.env`、Token、API Key 或其他本地敏感配置。

7. 验收
   - 通过 `pytest`。
   - 通过 `py_compile`。
   - 按 Issue 的验收标准做手动验证。

8. 更新文档
   - 如果用户可见能力发生变化，需要更新 `README.md`。
   - 如果开发流程或限制变化，需要更新 `docs/` 下对应文档。

9. 打 tag
   - 阶段版本完成后打 tag。
   - 示例：`v1.2-d`。

10. 关闭 Issue
    - 功能合并并验收后关闭 Issue。
    - 建议关闭评论：

      ```text
      该功能已完成并推送到 main。
      ```

## Issue 内容模板

```markdown
## 背景

说明为什么要做这个功能或修复。

## 目标

说明完成后项目应该具备什么能力。

## 任务清单

- [ ] 任务 1
- [ ] 任务 2
- [ ] 添加或更新测试
- [ ] 更新 README 或相关文档

## 验收标准

- [ ] `python -m pytest tests -v` 全部通过
- [ ] `py_compile` 全部通过
- [ ] 手动验证通过

## 限制

- 不做与本 Issue 无关的功能
- 不提交 `.env`、Token、API Key
- 不放宽已有安全边界
```

## 历史功能补录说明

V1.1-A 到 V1.2-C 的功能已经在缺少 Issue 的情况下完成。为保持开发记录完整，可以补录历史 Issue，并在 Issue 中明确说明：

```text
该 Issue 为历史功能补录，功能已完成。
```

补录后如果平台支持关闭 Issue，可以评论：

```text
该功能已完成并推送到 main，本 Issue 用于补录开发过程记录。
```
