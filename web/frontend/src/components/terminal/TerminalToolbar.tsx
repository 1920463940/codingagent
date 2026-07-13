import { ChevronDown, ChevronUp, Copy, Eraser, Maximize2 } from "lucide-react";

export function TerminalToolbar({
  taskTitle,
  collapsed,
  autoScroll,
  onToggle,
  onClear,
  onCopy,
  onAutoScroll,
  onMaximize
}: {
  taskTitle: string;
  collapsed: boolean;
  autoScroll: boolean;
  onToggle: () => void;
  onClear: () => void;
  onCopy: () => void;
  onAutoScroll: () => void;
  onMaximize: () => void;
}) {
  return (
    <header className="terminal-toolbar">
      <div>
        <strong>Terminal output</strong>
        <span>{taskTitle || "No task"}</span>
      </div>
      <div className="terminal-actions">
        <span>pytest / bash / py_compile</span>
        <button className="terminal-button" type="button" onClick={onClear}>
          <Eraser size={14} />
          Clear
        </button>
        <button className="terminal-button" type="button" onClick={onCopy}>
          <Copy size={14} />
          Copy
        </button>
        <button className="terminal-button" type="button" onClick={onAutoScroll}>
          {autoScroll ? "Auto" : "Manual"}
        </button>
        <button className="terminal-button" type="button" onClick={onMaximize}>
          <Maximize2 size={14} />
        </button>
        <button className="terminal-button" type="button" onClick={onToggle}>
          {collapsed ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>
      </div>
    </header>
  );
}
