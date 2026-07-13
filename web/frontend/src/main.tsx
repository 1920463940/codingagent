import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Check,
  Clock,
  FileText,
  GitCompare,
  History,
  Loader2,
  MemoryStick,
  Play,
  Plus,
  Search,
  ShieldAlert,
  Trash2,
  X
} from "lucide-react";
import "./styles.css";

type TaskStatus = "idle" | "running" | "waiting_approval" | "completed" | "failed";

type PendingApproval = {
  id: string;
  tool_name: string;
  args_summary: string;
};

type ToolOutput = {
  tool_name: string;
  status: string;
  result_summary: string;
};

type TaskState = {
  status: TaskStatus;
  final_answer?: string | null;
  error?: string | null;
  pending_approval?: PendingApproval | null;
  tool_outputs: ToolOutput[];
};

type MemoryRecord = {
  id: string;
  text: string;
  tags?: string[];
  created_at?: string;
  similarity?: number;
};

type TabKey = "trace" | "changes" | "context" | "memory";

const emptyTask: TaskState = {
  status: "idle",
  final_answer: null,
  error: null,
  pending_approval: null,
  tool_outputs: []
};

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
    ...options
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

function StatusIcon({ status }: { status: TaskStatus }) {
  if (status === "running") return <Loader2 className="spin" size={16} />;
  if (status === "waiting_approval") return <ShieldAlert size={16} />;
  if (status === "failed") return <X size={16} />;
  if (status === "completed") return <Check size={16} />;
  return <Clock size={16} />;
}

function App() {
  const [task, setTask] = useState<TaskState>(emptyTask);
  const [prompt, setPrompt] = useState("");
  const [activeTab, setActiveTab] = useState<TabKey>("trace");
  const [trace, setTrace] = useState("");
  const [report, setReport] = useState("");
  const [changes, setChanges] = useState("");
  const [context, setContext] = useState({ overview: "", detail: "" });
  const [memories, setMemories] = useState<MemoryRecord[]>([]);
  const [memoryText, setMemoryText] = useState("");
  const [memoryQuery, setMemoryQuery] = useState("");
  const [notice, setNotice] = useState("");

  const busy = task.status === "running" || task.status === "waiting_approval";
  const statusTone = useMemo(() => `status ${task.status}`, [task.status]);

  async function refreshTask() {
    const next = await api<TaskState>("/api/task");
    setTask((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
  }

  async function refreshPanels() {
    const [traceData, reportData, changesData, contextData, memoryData] = await Promise.all([
      api<{ text: string }>("/api/trace"),
      api<{ text: string }>("/api/report"),
      api<{ text: string }>("/api/changes"),
      api<{ overview: string; detail: string }>("/api/context"),
      api<{ items: MemoryRecord[] }>("/api/memory")
    ]);
    setTrace((prev) => (prev === traceData.text ? prev : traceData.text));
    setReport((prev) => (prev === reportData.text ? prev : reportData.text));
    setChanges((prev) => (prev === changesData.text ? prev : changesData.text));
    setContext((prev) => (JSON.stringify(prev) === JSON.stringify(contextData) ? prev : contextData));
    setMemories((prev) => (JSON.stringify(prev) === JSON.stringify(memoryData.items) ? prev : memoryData.items));
  }

  useEffect(() => {
    refreshTask().catch((error) => setNotice(error.message));
    refreshPanels().catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => {
      refreshTask().catch((error) => setNotice(error.message));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [busy]);

  useEffect(() => {
    if (task.status === "completed" || task.status === "failed" || task.status === "waiting_approval") {
      refreshPanels().catch(() => undefined);
    }
  }, [task.status]);

  async function startTask() {
    const clean = prompt.trim();
    if (!clean) return;
    setNotice("");
    await api("/api/task", {
      method: "POST",
      body: JSON.stringify({ prompt: clean })
    });
    setPrompt("");
    await refreshTask();
  }

  async function submitApproval(approved: boolean) {
    setNotice("");
    await api("/api/approval", {
      method: "POST",
      body: JSON.stringify({ approved })
    });
    await refreshTask();
  }

  async function addMemory() {
    const clean = memoryText.trim();
    if (!clean) return;
    await api<MemoryRecord>("/api/memory", {
      method: "POST",
      body: JSON.stringify({ text: clean, tags: [] })
    });
    setMemoryText("");
    await refreshPanels();
  }

  async function searchMemory(kind: "keyword" | "semantic") {
    const endpoint = kind === "keyword" ? "/api/memory/search" : "/api/memory/semantic-search";
    const data = await api<{ items: MemoryRecord[] }>(`${endpoint}?q=${encodeURIComponent(memoryQuery)}`);
    setMemories(data.items);
  }

  async function deleteMemory(id: string) {
    await api(`/api/memory/${encodeURIComponent(id)}`, { method: "DELETE" });
    await refreshPanels();
  }

  return (
    <main className="shell">
      <aside className="left-rail">
        <div className="brand">
          <div className="mark">CA</div>
          <div>
            <h1>Agent Console</h1>
            <p>Local Web UI Lite</p>
          </div>
        </div>

        <section className="status-panel">
          <div className={statusTone}>
            <StatusIcon status={task.status} />
            <span>{task.status}</span>
          </div>
          <div className="task-list">
            <div className="task-row active">
              <span>Current task</span>
              <small>{task.final_answer ? "answered" : busy ? "in progress" : "ready"}</small>
            </div>
            {task.tool_outputs.map((item, index) => (
              <div className="task-row" key={`${item.tool_name}-${index}`}>
                <span>{item.tool_name}</span>
                <small>{item.status}</small>
              </div>
            ))}
          </div>
        </section>
      </aside>

      <section className="center">
        <header className="topbar">
          <div>
            <h2>Task</h2>
            <p>Single local agent session, serial execution.</p>
          </div>
          <button className="icon-button" title="Refresh" onClick={() => refreshTask()}>
            <History size={18} />
          </button>
        </header>

        <div className="composer">
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Describe the local coding task..."
            disabled={busy}
          />
          <button className="primary" onClick={startTask} disabled={busy || !prompt.trim()}>
            <Play size={17} />
            Run
          </button>
        </div>

        {notice && <div className="notice">{notice}</div>}

        <section className="answer">
          <div className="section-title">
            <FileText size={17} />
            <span>Agent Output</span>
          </div>
          <pre>{task.error || task.final_answer || "No answer yet."}</pre>
        </section>
      </section>

      <aside className="right-rail">
        <nav className="tabs" aria-label="Inspection panels">
          <button className={activeTab === "trace" ? "selected" : ""} onClick={() => setActiveTab("trace")}>
            <History size={16} />
            Trace
          </button>
          <button className={activeTab === "changes" ? "selected" : ""} onClick={() => setActiveTab("changes")}>
            <GitCompare size={16} />
            Changes
          </button>
          <button className={activeTab === "context" ? "selected" : ""} onClick={() => setActiveTab("context")}>
            <FileText size={16} />
            Context
          </button>
          <button className={activeTab === "memory" ? "selected" : ""} onClick={() => setActiveTab("memory")}>
            <MemoryStick size={16} />
            Memory
          </button>
        </nav>

        <div className="tab-body">
          {activeTab === "trace" && (
            <>
              <pre>{trace || "No trace yet."}</pre>
              <details>
                <summary>Report</summary>
                <pre>{report || "No report yet."}</pre>
              </details>
            </>
          )}
          {activeTab === "changes" && <pre>{changes || "No changes yet."}</pre>}
          {activeTab === "context" && (
            <>
              <pre>{context.overview || "No context data yet."}</pre>
              <pre>{context.detail || "No compression detail yet."}</pre>
            </>
          )}
          {activeTab === "memory" && (
            <div className="memory-panel">
              <div className="memory-add">
                <input
                  value={memoryText}
                  onChange={(event) => setMemoryText(event.target.value)}
                  placeholder="Add memory..."
                />
                <button className="icon-button" title="Add memory" onClick={addMemory}>
                  <Plus size={17} />
                </button>
              </div>
              <div className="memory-search">
                <input
                  value={memoryQuery}
                  onChange={(event) => setMemoryQuery(event.target.value)}
                  placeholder="Search memory..."
                />
                <button className="icon-button" title="Keyword search" onClick={() => searchMemory("keyword")}>
                  <Search size={17} />
                </button>
                <button className="small-button" onClick={() => searchMemory("semantic")}>Semantic</button>
              </div>
              <div className="memory-list">
                {memories.map((item) => (
                  <article className="memory-item" key={item.id}>
                    <div>
                      <strong>{item.id}</strong>
                      <p>{item.text}</p>
                      {typeof item.similarity === "number" && <small>{item.similarity.toFixed(3)}</small>}
                    </div>
                    <button className="icon-button danger" title="Delete memory" onClick={() => deleteMemory(item.id)}>
                      <Trash2 size={16} />
                    </button>
                  </article>
                ))}
                {!memories.length && <p className="empty">No memories.</p>}
              </div>
            </div>
          )}
        </div>
      </aside>

      {task.status === "waiting_approval" && task.pending_approval && (
        <div className="modal-backdrop">
          <div className="approval-modal" role="dialog" aria-modal="true">
            <div className="section-title">
              <ShieldAlert size={19} />
              <span>Write Approval</span>
            </div>
            <h3>{task.pending_approval.tool_name}</h3>
            <pre>{task.pending_approval.args_summary}</pre>
            <div className="modal-actions">
              <button className="secondary" onClick={() => submitApproval(false)}>
                <X size={17} />
                Deny
              </button>
              <button className="primary" onClick={() => submitApproval(true)}>
                <Check size={17} />
                Allow
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
