import type { WorkspaceTask } from "../../api/types";
import { TaskListItem } from "./TaskListItem";

type TaskGroup = {
  title: string;
  items: WorkspaceTask[];
};

export function TaskList({
  tasks,
  activeTaskId,
  onOpen,
  onRename,
  onDelete,
  onReport
}: {
  tasks: WorkspaceTask[];
  activeTaskId: string | null;
  onOpen: (taskId: string) => void;
  onRename: (task: WorkspaceTask) => void;
  onDelete: (task: WorkspaceTask) => void;
  onReport: (taskId: string) => void;
}) {
  const groups = groupTasks(tasks);
  if (!tasks.length) {
    return <div className="empty-state">No tasks yet. Create a task to begin.</div>;
  }

  return (
    <div className="task-list">
      {groups.map((group) => (
        <section key={group.title}>
          <h3>{group.title}</h3>
          {group.items.map((task) => (
            <TaskListItem
              key={task.id}
              task={task}
              active={task.id === activeTaskId}
              onOpen={() => onOpen(task.id)}
              onRename={() => onRename(task)}
              onDelete={() => onDelete(task)}
              onReport={() => onReport(task.id)}
            />
          ))}
        </section>
      ))}
    </div>
  );
}

function groupTasks(tasks: WorkspaceTask[]): TaskGroup[] {
  const now = Date.now();
  const dayMs = 24 * 60 * 60 * 1000;
  const groups: TaskGroup[] = [
    { title: "Today", items: [] },
    { title: "Last 7 days", items: [] },
    { title: "Earlier", items: [] }
  ];

  for (const task of tasks) {
    const age = now - new Date(task.updated_at).getTime();
    if (age < dayMs) groups[0].items.push(task);
    else if (age < 7 * dayMs) groups[1].items.push(task);
    else groups[2].items.push(task);
  }
  return groups.filter((group) => group.items.length);
}
