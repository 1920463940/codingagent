import { Copy } from "lucide-react";

export function ReportPanel({ text }: { text: string }) {
  return (
    <div className="inspector-panel">
      <div className="panel-toolbar">
        <span>Markdown report</span>
        <button className="ghost-button" type="button" onClick={() => navigator.clipboard?.writeText(text).catch(() => undefined)}>
          <Copy size={14} />
          Copy Markdown
        </button>
      </div>
      <pre>{text || "No report yet."}</pre>
    </div>
  );
}
