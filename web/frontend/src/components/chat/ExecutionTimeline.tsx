import type { TaskState, WorkspaceTask } from "../../api/types";
import { AgentMessage } from "./AgentMessage";
import { ToolResultCard } from "./ToolResultCard";
import { UserMessage } from "./UserMessage";

export function ExecutionTimeline({ task, state }: { task?: WorkspaceTask; state: TaskState }) {
  const hasOutput = state.final_answer || state.error || state.tool_outputs.length || task?.summary;
  if (!hasOutput) {
    return <div className="empty-state">No execution output yet.</div>;
  }

  return (
    <div className="timeline">
      <UserMessage text={task?.summary || ""} />
      {state.tool_outputs.map((output, index) => (
        <ToolResultCard key={`${output.tool_name}-${index}`} output={output} />
      ))}
      <AgentMessage text={state.error || state.final_answer} error={Boolean(state.error)} />
    </div>
  );
}
