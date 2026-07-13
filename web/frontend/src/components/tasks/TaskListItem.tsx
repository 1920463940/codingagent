import { Copy, FileText, MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import type { WorkspaceTask } from "../../api/types";
import { TaskStatusBadge } from "./TaskStatusBadge";

export function TaskListItem({
  task,
  active,
  onOpen,
  onRename,
  onDelete,
  onReport
}: {
  task: WorkspaceTask;
  active: boolean;
  onOpen: () => void;
  onRename: () => void;
  onDelete: () => void;
  onReport: () => void;
}) {
  const copyTitle = () => navigator.clipboard?.writeText(task.title).catch(() => undefined);
  const cannotDelete = task.status === "running" || task.status === "waiting_approval";

  return (
    <article className={`task-item ${active ? "active" : ""}`}>
      <button className="task-main" type="button" onClick={onOpen}>
        <TaskStatusBadge status={task.status} compact />
        <span className="task-title">{task.title}</span>
        <span className="task-time">{formatRelative(task.updated_at)}</span>
        <span className="task-summary">{task.summary || "No activity yet."}</span>
      </button>
      <div className="task-flags" aria-label="Task flags">
        {task.has_pending_approval && <span>approval</span>}
        {task.unread && <span>new</span>}
        {task.has_changes && <span>files</span>}
        {task.legacy_snapshot && <span>legacy</span>}
      </div>
      <details className="task-menu">
        <summary aria-label="Task actions">
          <MoreHorizontal size={16} />
        </summary>
        <div>
          <button type="button" onClick={onRename}>
            <Pencil size={14} /> Rename
          </button>
          <button type="button" onClick={copyTitle}>
            <Copy size={14} /> Copy title
          </button>
          <button type="button" onClick={onReport}>
            <FileText size={14} /> View report
          </button>
          <button type="button" onClick={onDelete} disabled={cannotDelete}>
            <Trash2 size={14} /> Delete
          </button>
        </div>
      </details>
    </article>
  );
}

function formatRelative(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}
