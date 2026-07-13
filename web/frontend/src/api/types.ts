export type TaskStatus = "idle" | "running" | "waiting_approval" | "completed" | "failed" | "interrupted";

export type PendingApproval = {
  id: string;
  tool_name: string;
  args_summary: string;
};

export type ToolOutput = {
  tool_name: string;
  status: string;
  result_summary: string;
};

export type DisplayMessage = {
  id: string;
  role: "user" | "assistant" | "system" | "error";
  content: string;
  created_at: string;
};

export type TaskState = {
  id?: string | null;
  title?: string | null;
  status: TaskStatus;
  final_answer?: string | null;
  error?: string | null;
  pending_approval?: PendingApproval | null;
  tool_outputs: ToolOutput[];
  updated_at?: string | null;
  selected_skills: string[];
  display_messages: DisplayMessage[];
  legacy_snapshot: boolean;
};

export type WorkspaceTask = {
  id: string;
  title: string;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
  summary: string;
  unread: boolean;
  has_pending_approval: boolean;
  has_changes: boolean;
  selected_skills: string[];
  legacy_snapshot: boolean;
};

export type TaskListResponse = {
  active_task_id?: string | null;
  items: WorkspaceTask[];
};

export type TextResponse = {
  text: string;
};

export type ContextResponse = {
  overview: string;
  detail: string;
};

export type MemoryRecord = {
  id: string;
  text: string;
  tags?: string[];
  created_at?: string;
  updated_at?: string;
  similarity?: number;
};

export type TerminalEntry = {
  id: string;
  kind: string;
  stream: "stdout" | "stderr" | "system";
  text: string;
  tool_name?: string | null;
  status?: string | null;
};

export type TerminalResponse = {
  items: TerminalEntry[];
  truncated: boolean;
  max_items: number;
};

export type SkillRecord = {
  slug: string;
  title: string;
  content: string;
  updated_at?: string | null;
};

export const emptyTaskState: TaskState = {
  id: null,
  title: "New task",
  status: "idle",
  final_answer: null,
  error: null,
  pending_approval: null,
  tool_outputs: [],
  selected_skills: [],
  display_messages: [],
  legacy_snapshot: false
};
