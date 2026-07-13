import type { ReactNode } from "react";

export function WorkspaceShell({
  header,
  left,
  main,
  right,
  terminal,
  leftOpen,
  rightOpen,
  terminalOpen
}: {
  header: ReactNode;
  left: ReactNode;
  main: ReactNode;
  right: ReactNode;
  terminal: ReactNode;
  leftOpen: boolean;
  rightOpen: boolean;
  terminalOpen: boolean;
}) {
  return (
    <div
      className={`workspace-shell ${leftOpen ? "left-open" : "left-closed"} ${rightOpen ? "right-open" : "right-closed"} ${
        terminalOpen ? "terminal-open" : "terminal-closed"
      }`}
    >
      {header}
      <div className="workspace-body">
        {left}
        {main}
        {right}
      </div>
      {terminal}
    </div>
  );
}
