import type { TaskState, WorkspaceTask } from "../../api/types";
import { AgentMessage } from "./AgentMessage";
import { ToolResultCard } from "./ToolResultCard";
import { UserMessage } from "./UserMessage";

export function ExecutionTimeline({ task, state }: { task?: WorkspaceTask; state: TaskState }) {
  const messages = state.display_messages || [];
  const hasMessages = messages.length > 0;
  const hasOutput = hasMessages || state.final_answer || state.error || state.tool_outputs.length || task?.summary;
  if (!hasOutput) {
    return <div className="empty-state">No execution output yet.</div>;
  }

  let lastAssistantIndex = -1;
  messages.forEach((message, index) => {
    if (message.role === "assistant" || message.role === "error") {
      lastAssistantIndex = index;
    }
  });
  const hasDisplayedFinal = lastAssistantIndex >= 0;

  return (
    <div className="timeline">
      {hasMessages ? (
        messages.map((message, index) => (
          <div key={message.id}>
            {index === lastAssistantIndex &&
              state.tool_outputs.map((output, outputIndex) => (
                <ToolResultCard key={`${output.tool_name}-${outputIndex}`} output={output} />
              ))}
            {message.role === "user" ? (
              <UserMessage text={message.content} />
            ) : (
              <AgentMessage text={message.content} error={message.role === "error"} />
            )}
          </div>
        ))
      ) : (
        <UserMessage text={task?.summary || ""} />
      )}
      {!hasDisplayedFinal &&
        state.tool_outputs.map((output, index) => (
          <ToolResultCard key={`${output.tool_name}-${index}`} output={output} />
        ))}
      {!hasDisplayedFinal && <AgentMessage text={state.error || state.final_answer} error={Boolean(state.error)} />}
    </div>
  );
}
