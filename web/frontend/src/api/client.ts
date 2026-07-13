import type {
  ContextResponse,
  MemoryRecord,
  SkillRecord,
  TaskListResponse,
  TaskState,
  TerminalResponse,
  TextResponse,
  WorkspaceTask
} from "./types";

export async function api<T>(path: string, options?: RequestInit, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
    signal,
    ...options
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

export const client = {
  health: (signal?: AbortSignal) => api<{ status: string; version: string }>("/api/health", undefined, signal),
  getTask: (signal?: AbortSignal) => api<TaskState>("/api/task", undefined, signal),
  startTask: (prompt: string) =>
    api<{ status: string; message: string; task_id?: string | null }>("/api/task", {
      method: "POST",
      body: JSON.stringify({ prompt })
    }),
  approve: (approved: boolean) =>
    api<{ accepted: boolean; message: string }>("/api/approval", {
      method: "POST",
      body: JSON.stringify({ approved })
    }),

  listTasks: (signal?: AbortSignal) => api<TaskListResponse>("/api/tasks", undefined, signal),
  createTask: (title?: string) =>
    api<WorkspaceTask>("/api/tasks", {
      method: "POST",
      body: JSON.stringify({ title })
    }),
  updateTask: (taskId: string, payload: { title?: string; selected_skills?: string[] }) =>
    api<WorkspaceTask>(`/api/tasks/${encodeURIComponent(taskId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload)
    }),
  updateTaskSkills: (taskId: string, selected_skills: string[]) =>
    api<WorkspaceTask>(`/api/tasks/${encodeURIComponent(taskId)}/skills`, {
      method: "PUT",
      body: JSON.stringify({ selected_skills })
    }),
  deleteTask: (taskId: string) =>
    api<{ deleted: boolean; message: string }>(`/api/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" }),
  runTask: (taskId: string, prompt: string) =>
    api<{ status: string; message: string; task_id?: string | null }>(`/api/tasks/${encodeURIComponent(taskId)}/run`, {
      method: "POST",
      body: JSON.stringify({ prompt })
    }),
  getTaskStatus: (taskId: string, signal?: AbortSignal) =>
    api<TaskState>(`/api/tasks/${encodeURIComponent(taskId)}/status`, undefined, signal),
  approveTask: (taskId: string, approved: boolean) =>
    api<{ accepted: boolean; message: string }>(`/api/tasks/${encodeURIComponent(taskId)}/approval`, {
      method: "POST",
      body: JSON.stringify({ approved })
    }),
  getTaskTrace: (taskId: string, signal?: AbortSignal) =>
    api<TextResponse>(`/api/tasks/${encodeURIComponent(taskId)}/trace`, undefined, signal),
  getTaskChanges: (taskId: string, signal?: AbortSignal) =>
    api<TextResponse>(`/api/tasks/${encodeURIComponent(taskId)}/changes`, undefined, signal),
  getTaskContext: (taskId: string, signal?: AbortSignal) =>
    api<ContextResponse>(`/api/tasks/${encodeURIComponent(taskId)}/context`, undefined, signal),
  getTaskReport: (taskId: string, signal?: AbortSignal) =>
    api<TextResponse>(`/api/tasks/${encodeURIComponent(taskId)}/report`, undefined, signal),
  getTaskTerminal: (taskId: string, signal?: AbortSignal) =>
    api<TerminalResponse>(`/api/tasks/${encodeURIComponent(taskId)}/terminal`, undefined, signal),
  rollback: () => api<TextResponse>("/api/rollback", { method: "POST" }),

  listMemory: (signal?: AbortSignal) => api<{ items: MemoryRecord[] }>("/api/memory", undefined, signal),
  addMemory: (text: string, tags: string[] = []) =>
    api<MemoryRecord>("/api/memory", {
      method: "POST",
      body: JSON.stringify({ text, tags })
    }),
  searchMemory: (q: string, semantic = false, signal?: AbortSignal) =>
    api<{ items: MemoryRecord[] }>(
      `/api/memory/${semantic ? "semantic-search" : "search"}?q=${encodeURIComponent(q)}`,
      undefined,
      signal
    ),
  deleteMemory: (id: string) => api(`/api/memory/${encodeURIComponent(id)}`, { method: "DELETE" }),
  clearMemory: () => api<{ deleted_count: number; message: string }>("/api/memory", { method: "DELETE" }),

  listSkills: (q = "", signal?: AbortSignal) =>
    api<{ items: SkillRecord[] }>(`/api/skills?q=${encodeURIComponent(q)}`, undefined, signal),
  createSkill: (payload: { slug: string; title?: string; content: string }) =>
    api<SkillRecord>("/api/skills", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  updateSkill: (slug: string, payload: { title?: string; content?: string }) =>
    api<SkillRecord>(`/api/skills/${encodeURIComponent(slug)}`, {
      method: "PATCH",
      body: JSON.stringify(payload)
    }),
  deleteSkill: (slug: string) => api(`/api/skills/${encodeURIComponent(slug)}`, { method: "DELETE" })
};
