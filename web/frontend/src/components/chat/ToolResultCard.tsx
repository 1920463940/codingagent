import type { ToolOutput } from "../../api/types";

export function ToolResultCard({ output }: { output: ToolOutput }) {
  const isPytest = output.tool_name === "bash" || output.result_summary.toLowerCase().includes("pytest");
  const isError = ["failed", "pytest_failed", "canceled"].includes(output.status);
  return (
    <details className={`tool-card ${isError ? "tool-error" : ""} ${isPytest ? "tool-test" : ""}`}>
      <summary>
        <span>{output.tool_name || "tool"}</span>
        <strong>{output.status}</strong>
      </summary>
      <pre>{output.result_summary || "No output summary."}</pre>
    </details>
  );
}
