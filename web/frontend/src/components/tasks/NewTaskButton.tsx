import { Plus } from "lucide-react";

export function NewTaskButton({ onClick }: { onClick: () => void }) {
  return (
    <button className="primary-button wide" type="button" onClick={onClick}>
      <Plus size={16} />
      New task
    </button>
  );
}
