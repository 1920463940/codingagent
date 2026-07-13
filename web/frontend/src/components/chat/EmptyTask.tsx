import { FilePlus2 } from "lucide-react";

export function EmptyTask({ onNewTask }: { onNewTask: () => void }) {
  return (
    <div className="empty-task">
      <FilePlus2 size={24} />
      <h2>No task selected</h2>
      <p>Create a task to start a single serial Agent run.</p>
      <button className="primary-button" type="button" onClick={onNewTask}>
        New task
      </button>
    </div>
  );
}
