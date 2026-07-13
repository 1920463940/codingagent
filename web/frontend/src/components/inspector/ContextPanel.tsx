import type { ContextResponse } from "../../api/types";

export function ContextPanel({ context }: { context: ContextResponse }) {
  return (
    <div className="inspector-panel split-pre">
      <pre>{context.overview || "No context overview yet."}</pre>
      <pre>{context.detail || "No context detail yet."}</pre>
    </div>
  );
}
