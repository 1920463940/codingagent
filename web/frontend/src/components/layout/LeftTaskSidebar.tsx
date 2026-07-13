import { ChevronLeft, ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";
import type { WorkspaceTask } from "../../api/types";
import { NewTaskButton } from "../tasks/NewTaskButton";
import { TaskList } from "../tasks/TaskList";
import { TaskSearch } from "../tasks/TaskSearch";

export function LeftTaskSidebar({
  open,
  tasks,
  activeTaskId,
  focusToken,
  onToggle,
  onCreateTask,
  onOpenTask,
  onRenameTask,
  onDeleteTask,
  onReportTask
}: {
  open: boolean;
  tasks: WorkspaceTask[];
  activeTaskId: string | null;
  focusToken: number;
  onToggle: () => void;
  onCreateTask: () => void;
  onOpenTask: (taskId: string) => void;
  onRenameTask: (task: WorkspaceTask) => void;
  onDeleteTask: (task: WorkspaceTask) => void;
  onReportTask: (taskId: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const filtered = useMemo(() => {
    const normalized = query.toLowerCase();
    return tasks.filter((task) => {
      const statusMatch = statusFilter === "all" || task.status === statusFilter;
      const queryMatch = !normalized || `${task.title} ${task.summary}`.toLowerCase().includes(normalized);
      return statusMatch && queryMatch;
    });
  }, [query, statusFilter, tasks]);

  return (
    <aside className={`left-sidebar ${open ? "" : "collapsed"}`}>
      <div className="sidebar-toolbar">
        {open && <NewTaskButton onClick={onCreateTask} />}
        <button className="icon-button" type="button" aria-label="Collapse left sidebar" onClick={onToggle}>
          {open ? <ChevronLeft size={16} /> : <ChevronRight size={16} />}
        </button>
      </div>
      {open && (
        <>
          <TaskSearch value={query} onChange={setQuery} focusToken={focusToken} />
          <select className="select-control" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
            <option value="all">All statuses</option>
            <option value="idle">Idle</option>
            <option value="running">Running</option>
            <option value="waiting_approval">Waiting approval</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="interrupted">Interrupted</option>
          </select>
          <TaskList
            tasks={filtered}
            activeTaskId={activeTaskId}
            onOpen={onOpenTask}
            onRename={onRenameTask}
            onDelete={onDeleteTask}
            onReport={onReportTask}
          />
        </>
      )}
    </aside>
  );
}
