import { Copy } from "lucide-react";

export function TracePanel({ text }: { text: string }) {
  const eventTypes = ["llm", "tool", "approval", "final"];
  return (
    <div className="inspector-panel">
      <div className="panel-toolbar">
        <select className="select-control" defaultValue="all">
          <option value="all">All events</option>
          {eventTypes.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
        <button className="ghost-button" type="button" onClick={() => navigator.clipboard?.writeText(text).catch(() => undefined)}>
          <Copy size={14} />
          Copy
        </button>
      </div>
      <pre>{text || "No trace yet."}</pre>
    </div>
  );
}
