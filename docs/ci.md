# CI 自动测试

V1.6 在 `.cnb.yml` 中新增 CNB `main: push` 自动测试流程。每次推送到 `main` 后，CI 会创建虚拟环境、安装 `requirements.txt`，然后运行单元测试、离线评测和语法检查。

## CI 检查内容

CI 依次执行：

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest tests -v
.venv/bin/python scripts/run_evals.py
.venv/bin/python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py trace.py coding_tools/git_tools.py coding_tools/patch_tools.py
.venv/bin/python -m py_compile scripts/run_evals.py
```

这些检查不调用真实 LLM API，不需要 API Key，也不依赖 `.env`。

## 本地复现

在本地或 CNB WebIDE 中可执行：

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m py_compile llm.py tools.py agent.py context.py memory.py main.py session.py changes.py trace.py coding_tools/git_tools.py coding_tools/patch_tools.py
python -m py_compile scripts/run_evals.py
```

如果 Windows 本地临时目录权限异常，可以给 pytest 指定项目内临时目录：

```bash
python -m pytest tests -v --basetemp ../pytest-tmp-ci-local -p no:cacheprovider
```

## 各检查验证什么

- `pytest tests -v`：验证 ToolRegistry、Agent Loop、写入确认、上下文裁剪、summary、trace/report、git tools、apply_patch、rollback 和 eval runner 单元测试。
- `scripts/run_evals.py`：用 ScriptedLLM 离线驱动真实 Agent Loop 和真实工具，验证修 bug、拒绝写入、patch 恢复、pytest 失败续修和上下文观测等端到端场景。
- `py_compile`：检查核心模块、工具模块和 eval runner 的 Python 语法有效性。

## 常见失败原因

- 依赖未安装：确认 CI 或本地环境执行过 `python -m pip install -r requirements.txt`。
- Git 测试失败：临时测试仓库会设置 `commit.gpgsign false` 和 `--no-gpg-sign`，不应依赖全局 Git 身份或 CNB GPG 签名服务。
- eval 失败：优先查看失败 case 名称、失败步骤和原因；eval 使用独立临时 workspace，不应依赖真实项目当前文件状态。
- py_compile 失败：通常是语法错误或文件路径遗漏，先按 CI 命令本地复现。
