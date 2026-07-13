export function ToolCallCard({ title, text }: { title: string; text: string }) {
  return (
    <details className="tool-card">
      <summary>
        <span>{title}</span>
        <strong>summary</strong>
      </summary>
      <pre>{text}</pre>
    </details>
  );
}
