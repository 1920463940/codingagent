import { useEffect, useRef } from "react";
import type { TerminalEntry } from "../../api/types";

export function TerminalOutput({ items, autoScroll }: { items: TerminalEntry[]; autoScroll: boolean }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (autoScroll) ref.current?.scrollTo({ top: ref.current.scrollHeight });
  }, [autoScroll, items]);

  return (
    <div className="terminal-output" ref={ref}>
      {items.map((item) => (
        <pre className={`terminal-line ${item.stream} ${item.status || ""}`} key={item.id}>
          <span>{item.stream}</span>
          {item.tool_name && <strong>{item.tool_name}</strong>}
          <code>{item.text}</code>
        </pre>
      ))}
      {!items.length && <pre className="terminal-line system"><code>No terminal output for this task.</code></pre>}
    </div>
  );
}
