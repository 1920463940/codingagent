# codingAgent

当前产品版本：**V1.15.0**。

codingAgent 是一个本地单用户 Coding Agent。它包含 Rich CLI、Solo 一次性任务模式，以及 Codex-like Web Workspace。Web Workspace 支持可恢复的多对话、Skills、Trace、Changes、Context、Memory 和只读 Terminal。当前实现仍使用 HTTP 轮询，不支持 SSE 或 WebSocket；也不是公网多用户 SaaS。

## 重要边界

- 本项目默认在本地单用户环境运行。
- 当前没有操作系统级沙箱。工具有工作区路径限制、写入确认和命令白名单，但不能替代容器、虚拟机或系统权限隔离。
- Web 端保留写入确认：`write_file`、`edit_file`、`apply_patch` 只能通过 Agent approval callback 继续，不允许前端直接绕过。
- 全局仍是单任务串行：一个对话运行或等待确认时，其他对话可以查看，但不能并行运行 Agent。
- Memory 面板只做手动增删查，不会自动注入 Agent prompt。
- V1.15.0-B 已支持可选 MySQL Conversation/Message 持久化；默认仍使用 `.web-data` JSON Store，只有显式设置 `CONVERSATION_STORE_BACKEND=mysql` 才切换。
- 仓库不会自动 commit、tag、push 或发布 Release。

## 功能版本

| 版本 | 重点 |
| --- | --- |
| V1.10 | 本地 Web UI Lite：FastAPI 后端、Vite/React 三栏控制台、轮询状态、写入确认和 Memory 面板 |
| V1.11 | 一键启动脚本：CNB 动态预览地址、前后端进程管理、健康检查、Node/Python 依赖补齐 |
| V1.12 | Codex-like Agent Workspace：更完整的三栏工作台、任务列表、Inspector tabs、Skills 管理和只读 Terminal 体验 |
| V1.13 | 可恢复多对话：每个对话独立 `AgentSession`、Trace、Changes、Report、Terminal、Skills 和持久化恢复 |
| V1.14.0 | 产品化基线：统一版本/配置、生产 Web 启动、静态前端托管、CI/质量工具、文档和仓库治理文件 |
| V1.15.0-A | MySQL 数据库基础设施：SQLAlchemy 2.x ORM、Alembic migration、Docker Compose、数据库健康检查和 CI 集成 |
| V1.15.0-B | Conversation/Message MySQL 持久化：可选 MySQL 后端、revision 冲突检查、runtime sidecar 和 JSON 迁移命令 |

## 快速启动

CNB 或 Linux 容器中推荐：

```bash
./start.sh
```

成功后，标准输出只会打印一个前端地址，例如：

```text
https://xxxxxx-5173.cnb.run
```

`start.sh` 会创建 `.venv`、安装 Python 依赖、检查/安装 Node.js、执行 `npm ci` 或 `npm install`、启动 FastAPI `8000` 和 Vite `5173`，并确认：

- `http://127.0.0.1:8000/api/health`
- `http://127.0.0.1:5173/api/health`

停止：

```bash
./stop.sh
```

## Python 入口

保留旧入口：

```bash
python main.py --cli
python main.py --solo "检查并修复测试"
python main.py --web
```

新增产品化入口：

```bash
coding-agent cli
coding-agent solo "检查并修复测试"
coding-agent web --workspace .
```

生产 Web 模式会先构建 `web/frontend`，然后由 FastAPI 直接托管 `web/frontend/dist`，前后端共用同一个端口。默认监听 `127.0.0.1:8000`，可通过 `HOST`、`PORT` 或命令行参数覆盖。

开发 Web 模式仍保持：

- 后端：FastAPI `8000`
- 前端：Vite `5173`
- 前端通过 `/api` 代理到 `http://127.0.0.1:8000`

## 配置

配置集中在 `coding_agent.config.AppConfig`。支持的环境变量：

- `API_KEY`
- `BASE_URL`
- `MODEL_ID`
- `LLM_TIMEOUT`
- `WORKSPACE_ROOT`
- `DATA_DIR`
- `HOST`
- `PORT`
- `LOG_LEVEL`
- `DATABASE_URL`
- `DATABASE_POOL_SIZE`
- `DATABASE_MAX_OVERFLOW`
- `DATABASE_POOL_RECYCLE`
- `DATABASE_ECHO`
- `DATABASE_CONNECT_TIMEOUT`
- `CONVERSATION_STORE_BACKEND`

也兼容 CNB：

- `CNB_API_ENDPOINT`
- `CNB_REPO_SLUG`
- `CNB_TOKEN`

满足以下任意一种即可调用真实模型：

1. `BASE_URL` + `API_KEY`
2. `CNB_API_ENDPOINT` + `CNB_REPO_SLUG` + `CNB_TOKEN`

API Key、CNB Token、Authorization、Cookie 等敏感值不得进入日志、Trace、Report、持久化对话或 API 响应。

数据库 URL 中的密码在配置脱敏输出、健康检查和错误响应中显示为 `***`。数据库密码必须通过环境变量配置，MySQL 端口不应直接暴露到公网。

## MySQL 开发数据库

V1.15.0-A 只建立 MySQL 基础设施，尚未迁移 JSON Conversation 数据。启动本地开发数据库并应用迁移：

```bash
docker compose up -d mysql
alembic upgrade head
coding-agent web --workspace .
```

常用数据库命令：

```bash
docker compose ps
docker compose logs mysql
alembic current
alembic history
alembic downgrade -1
docker compose down
```

当前状态：

- 默认 `CONVERSATION_STORE_BACKEND=json`：Conversation、消息上下文、Trace、Changes、Report、Terminal 和 Skills 仍保存在 `.web-data/conversations/<uuid>.json`。
- 可选 `CONVERSATION_STORE_BACKEND=mysql`：Conversation metadata 和 `AgentSession` messages 只从 MySQL 读写，不静默回退 JSON。
- MySQL 模式下，Trace、Changes、Report、Terminal、Skills 等尚未迁移的运行时状态保存在 `.web-data/runtime/<uuid>.json` sidecar。
- Task、Trace、Approval、ChangeSet、Memory 的业务读写尚未迁入 MySQL。

切换到 MySQL conversation store：

```bash
docker compose up -d mysql
alembic upgrade head
CONVERSATION_STORE_BACKEND=mysql coding-agent web --workspace .
```

迁移已有 JSON 对话：

```bash
coding-agent migrate-conversations --from-json --dry-run --data-dir .web-data
coding-agent migrate-conversations --from-json --data-dir .web-data
```

迁移不会删除源 JSON 文件。冲突检测只比较 conversation id、title、status 和规范化 messages，忽略 runtime sidecar、revision 和存储时间戳。

## Web Workspace

Web Workspace 的左侧是真实对话列表。每个对话都有独立：

- `AgentSession`
- 消息上下文和 summary
- `selected_skills`
- Trace
- Changes
- Report
- Terminal 输出快照

对话数据保存到：

```text
.web-data/conversations/<uuid>.json
```

后端重启后，`idle`、`completed`、`failed` 对话可以恢复并继续交流。重启前仍处于 `running` 或 `waiting_approval` 的对话会标记为 `interrupted`，不会自动恢复 pending approval，也不会自动执行未完成写入。

## API 概览

多对话 API：

- `GET/POST /api/tasks`
- `GET/PATCH/DELETE /api/tasks/{id}`
- `POST /api/tasks/{id}/run`
- `GET /api/tasks/{id}/status`
- `POST /api/tasks/{id}/approval`
- `GET /api/tasks/{id}/trace`
- `GET /api/tasks/{id}/changes`
- `GET /api/tasks/{id}/context`
- `GET /api/tasks/{id}/report`
- `GET /api/tasks/{id}/terminal`
- `PUT /api/tasks/{id}/skills`

兼容 API 仍保留：

- `GET/POST /api/task`
- `POST /api/approval`
- `GET /api/trace`
- `GET /api/context`
- `GET /api/changes`
- `GET /api/report`

## 验证

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m compileall -q coding_agent cli coding_tools web/backend scripts alembic agent.py changes.py context.py llm.py main.py memory.py prompts.py session.py tools.py trace.py _env.py
ruff check .
ruff format --check .
mypy coding_agent web/backend main.py _env.py
alembic upgrade head
alembic current
cd web/frontend
npm ci
npm run typecheck
npm run build
```

MySQL 集成测试需要测试 `DATABASE_URL`：

```bash
pytest -m mysql -v
alembic downgrade -1
alembic upgrade head
```

CI 不依赖真实 API Key，离线 eval 使用 fake/scripted LLM。

## 演示与答辩流程

演示脚本见 `docs/demo-script.md`。演示前建议先运行：

```bash
python scripts/demo_check.py
python scripts/run_evals.py
```

CLI 演示仍可使用：

```bash
python main.py --cli
python main.py --solo "检查 demo_workspace"
```

## 仓库文件

- `CHANGELOG.md`：版本变更记录
- `CONTRIBUTING.md`：贡献说明
- `SECURITY.md`：漏洞报告和安全边界
- `docs/architecture.md`：架构说明
- `docs/security-model.md`：安全模型

更多演示流程见 `docs/demo-script.md`。
