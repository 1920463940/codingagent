import { FileText, Plus, RotateCcw } from "lucide-react";
import type { TaskState, WorkspaceTask } from "../../api/types";
import { TaskStatusBadge } from "../tasks/TaskStatusBadge";

export function TaskHeader({
  task,
  state,
  selectedSkills,
  onNewTask,
  onOpenReport,
  onClearDisplay
}: {
  task?: WorkspaceTask;
  state: TaskState;
  selectedSkills: string[];
  onNewTask: () => void;
  onOpenReport: () => void;
  onClearDisplay: () => void;
}) {
  return (
    <header className="task-header">
      <div>
        <div className="task-heading-row">
          <h2>{state.title || task?.title || "New task"}</h2>
          <TaskStatusBadge status={state.status} />
        </div>
        <p>
          Created {task?.created_at ? formatDate(task.created_at) : "not yet"} · Updated{" "}
          {state.updated_at || task?.updated_at ? formatDate(state.updated_at || task?.updated_at || "") : "not yet"}
        </p>
        <div className="skill-chips">
          {(state.legacy_snapshot || task?.legacy_snapshot) && <span>legacy snapshot</span>}
          {selectedSkills.length ? selectedSkills.map((skill) => <span key={skill}>{skill}</span>) : <span>No skills selected</span>}
        </div>
      </div>
      <div className="task-header-actions">
        <button className="ghost-button" type="button" onClick={onOpenReport}>
          <FileText size={15} />
          Report
        </button>
        <button className="ghost-button" type="button" onClick={onClearDisplay}>
          <RotateCcw size={15} />
          Clear display
        </button>
        <button className="primary-button" type="button" onClick={onNewTask}>
          <Plus size={15} />
          New
        </button>
      </div>
    </header>
  );
}

function formatDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "unknown";
  return date.toLocaleString([], { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}
