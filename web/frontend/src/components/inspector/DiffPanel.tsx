import { RotateCcw } from "lucide-react";

export function DiffPanel({ text, onRollback }: { text: string; onRollback: () => void }) {
  return (
    <div className="inspector-panel">
      <div className="panel-toolbar">
        <span>Agent changes and git diff summaries</span>
        <button className="ghost-button" type="button" onClick={onRollback}>
          <RotateCcw size={14} />
          Rollback
        </button>
      </div>
      <pre className="diff-view">{text || "No changes yet."}</pre>
    </div>
  );
}
