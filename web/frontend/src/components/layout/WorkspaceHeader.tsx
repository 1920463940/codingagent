import {
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Settings,
  TerminalSquare
} from "lucide-react";
import type { TaskStatus } from "../../api/types";
import { TaskStatusBadge } from "../tasks/TaskStatusBadge";

export function WorkspaceHeader({
  status,
  connection,
  workspaceName,
  branch,
  shortPath,
  modelName,
  leftOpen,
  rightOpen,
  terminalOpen,
  onToggleLeft,
  onToggleRight,
  onToggleTerminal
}: {
  status: TaskStatus | "disconnected";
  connection: "connected" | "disconnected";
  workspaceName: string;
  branch: string;
  shortPath: string;
  modelName: string;
  leftOpen: boolean;
  rightOpen: boolean;
  terminalOpen: boolean;
  onToggleLeft: () => void;
  onToggleRight: () => void;
  onToggleTerminal: () => void;
}) {
  return (
    <header className="workspace-header">
      <div className="workspace-brand">
        <div className="brand-mark">CA</div>
        <div>
          <h1>Mini Coding Agent</h1>
          <p>
            {workspaceName} <span>{branch}</span> <span>{shortPath}</span>
          </p>
        </div>
      </div>
      <div className="workspace-status">
        {status === "disconnected" ? (
          <span className="status-badge status-failed">Disconnected</span>
        ) : (
          <TaskStatusBadge status={status} />
        )}
        <span className={`connection ${connection}`}>{connection === "connected" ? "Backend connected" : "Backend offline"}</span>
        <span className="model-pill">{modelName}</span>
        <button className="icon-button" type="button" aria-label="Toggle left sidebar" onClick={onToggleLeft}>
          {leftOpen ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />}
        </button>
        <button className="icon-button" type="button" aria-label="Toggle inspector" onClick={onToggleRight}>
          {rightOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
        </button>
        <button className="icon-button" type="button" aria-label="Toggle terminal" onClick={onToggleTerminal}>
          <TerminalSquare size={16} />
          <span className="sr-only">{terminalOpen ? "Hide terminal" : "Show terminal"}</span>
        </button>
        <button className="icon-button" type="button" aria-label="Settings">
          <Settings size={16} />
        </button>
      </div>
    </header>
  );
}
