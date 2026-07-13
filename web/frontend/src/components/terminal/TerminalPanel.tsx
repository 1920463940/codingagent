import { useState } from "react";
import type { TerminalEntry } from "../../api/types";
import { TerminalOutput } from "./TerminalOutput";
import { TerminalToolbar } from "./TerminalToolbar";

export function TerminalPanel({
  taskTitle,
  items,
  autoScroll,
  onAutoScroll,
  onClear,
  height,
  collapsed,
  onToggleCollapsed,
  onHeight
}: {
  taskTitle: string;
  items: TerminalEntry[];
  autoScroll: boolean;
  onAutoScroll: () => void;
  onClear: () => void;
  height: number;
  collapsed: boolean;
  onToggleCollapsed: () => void;
  onHeight: (height: number) => void;
}) {
  const [maximized, setMaximized] = useState(false);
  const text = items.map((item) => `[${item.stream}] ${item.tool_name || item.kind}: ${item.text}`).join("\n");

  const beginResize = (event: React.MouseEvent<HTMLDivElement>) => {
    event.preventDefault();
    const startY = event.clientY;
    const startHeight = height;
    const move = (moveEvent: MouseEvent) => {
      const next = Math.min(520, Math.max(160, startHeight - (moveEvent.clientY - startY)));
      onHeight(next);
    };
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  };

  return (
    <section
      className={`bottom-terminal ${collapsed ? "collapsed" : ""} ${maximized ? "maximized" : ""}`}
      style={{ height: collapsed ? 42 : maximized ? "70vh" : height }}
    >
      {!collapsed && <div className="terminal-resize" onMouseDown={beginResize} />}
      <TerminalToolbar
        taskTitle={taskTitle}
        collapsed={collapsed}
        autoScroll={autoScroll}
        onToggle={onToggleCollapsed}
        onClear={onClear}
        onCopy={() => navigator.clipboard?.writeText(text).catch(() => undefined)}
        onAutoScroll={onAutoScroll}
        onMaximize={() => setMaximized((value) => !value)}
      />
      {!collapsed && <TerminalOutput items={items} autoScroll={autoScroll} />}
    </section>
  );
}
