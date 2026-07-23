# codingAgent V1.15.0 Demo Script

本脚本用于演示当前 main 分支的真实能力。演示时请强调：这是本地单用户产品，Web 端仍使用轮询，不支持 SSE/WebSocket，也没有操作系统级沙箱。

## 1. 环境检查

```bash
python --version
node --version
npm --version
python -m pytest tests -v
python scripts/run_evals.py
```

如果在 CNB Workspace 中：

```bash
./start.sh
```

复制标准输出中的唯一 URL，打开后应看到 Web Workspace。停止服务：

```bash
./stop.sh
```

## 2. CLI 模式

```bash
python main.py --cli
```

或安装后：

```bash
coding-agent cli
```

演示点：

- Rich CLI banner 和工具列表。
- `/help`、`/trace`、`/report`、`/context`、`/changes`。
- 遇到写入工具时需要确认。
- `/memory`、`/remember`、`/search-memory`、`/semantic-memory`。
- `/rollback` 会要求确认后回滚本轮修改。

## 3. Solo 模式

```bash
python main.py --solo "检查 demo_workspace 并说明当前测试状态"
coding-agent solo "检查 demo_workspace 并说明当前测试状态"
```

演示点：

- 一次性任务启动后自动退出。
- Solo 模式适合脚本化检查，但仍走同一 Agent 工具链。

## 4. Web Workspace 开发模式

开发模式保持两个端口：

```bash
.venv/bin/python -m uvicorn web.backend.app:app --host 0.0.0.0 --port 8000 --log-level info
cd web/frontend
npm run dev -- --host 0.0.0.0 --port 5173
```

Vite 通过 `/api` 代理到 `http://127.0.0.1:8000`。前端源码不应硬编码 localhost、127.0.0.1 或后端端口。

## 5. Web Workspace 生产模式

```bash
coding-agent web --workspace .
```

演示点：

- 命令会先构建 React。
- FastAPI 直接托管 `web/frontend/dist`。
- 默认监听 `127.0.0.1:8000`。
- 非 `/api` 路由走 SPA fallback，`/api/*` 仍返回 JSON 或 API 404。

## 6. 多对话和持久化恢复

在 Web 左侧：

1. 新建对话 A，发送一条任务。
2. 新建对话 B，发送不同任务。
3. 切回 A，继续追问，确认 Agent 记得 A 的上下文且没有混入 B。
4. 重启后端，再打开 A，继续发送消息。

说明点：

- 每个对话拥有独立 `AgentSession`、summary、Trace、Changes、Report、Terminal 和 Skills。
- 数据保存在 `.web-data/conversations/<uuid>.json`。
- 后端重启时未完成的 `running` / `waiting_approval` 会变为 `interrupted`，不会自动恢复旧写入。

可选 MySQL Conversation/Message 后端演示：

```bash
docker compose up -d mysql
alembic upgrade head
coding-agent migrate-conversations --from-json --dry-run --data-dir .web-data
CONVERSATION_STORE_BACKEND=mysql coding-agent web --workspace .
```

说明点：

- 默认仍是 JSON 后端，只有设置 `CONVERSATION_STORE_BACKEND=mysql` 才启用 MySQL。
- MySQL 模式只迁移 Conversation metadata 和 AgentSession messages。
- Trace、Changes、Skills、Terminal 等运行时状态仍由 `.web-data/runtime/<uuid>.json` sidecar 保存。
- MySQL 不可用时，健康检查显示 degraded，Conversation API 返回 503，不会静默回退 JSON。

## 7. Skills

在右侧 Skills 面板：

1. 创建一个 skill。
2. 给对话 A 选择该 skill。
3. 切换到对话 B，确认 B 的 selected skills 为空。
4. 回到 A，确认 skill 仍在。

说明：V1.14.0 保留对话级 selected skills，但不做自动记忆注入。

## 8. Trace / Changes / Context / Memory / Terminal

右侧 Inspector tabs：

- Trace：查看最近一次任务的工具调用链。
- Changes：查看 Agent 记录的文件修改，可配合 CLI rollback。
- Context：查看上下文概览和压缩详情。
- Memory：手动添加、关键词搜索、语义搜索、删除。
- Terminal：只读展示工具输出摘要，不提供任意 Shell 控制台。

## 9. 验收命令

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m compileall -q coding_agent cli coding_tools web/backend scripts alembic agent.py changes.py context.py llm.py main.py memory.py prompts.py session.py tools.py trace.py _env.py
ruff check .
ruff format --check .
mypy coding_agent web/backend main.py _env.py
cd web/frontend
npm ci
npm run typecheck
npm run build
cd ../..
git diff --check
```
