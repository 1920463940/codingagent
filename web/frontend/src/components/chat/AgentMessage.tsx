import { Copy } from "lucide-react";

export function AgentMessage({ text, error = false }: { text?: string | null; error?: boolean }) {
  const content = text || "No agent answer yet.";
  return (
    <article className={`message agent-message ${error ? "error-message" : ""}`}>
      <div className="message-label">{error ? "Error" : "Agent"}</div>
      <MarkdownLite text={content} />
    </article>
  );
}

function MarkdownLite({ text }: { text: string }) {
  const blocks = splitCodeBlocks(text);
  return (
    <div className="markdown-lite">
      {blocks.map((block, index) =>
        block.kind === "code" ? (
          <div className="code-block" key={index}>
            <button
              className="copy-code"
              type="button"
              aria-label="Copy code block"
              onClick={() => navigator.clipboard?.writeText(block.text).catch(() => undefined)}
            >
              <Copy size={14} />
            </button>
            <pre>{block.text}</pre>
          </div>
        ) : (
          <p key={index}>{block.text}</p>
        )
      )}
    </div>
  );
}

function splitCodeBlocks(text: string): { kind: "text" | "code"; text: string }[] {
  const result: { kind: "text" | "code"; text: string }[] = [];
  const parts = text.split(/```/g);
  parts.forEach((part, index) => {
    const trimmed = part.trim();
    if (!trimmed) return;
    result.push({ kind: index % 2 === 1 ? "code" : "text", text: trimmed });
  });
  return result.length ? result : [{ kind: "text", text }];
}
