import type { TaskState, WorkspaceTask } from "../../api/types";
import { ApprovalDialog } from "../chat/ApprovalDialog";
import { Composer } from "../chat/Composer";
import { EmptyTask } from "../chat/EmptyTask";
import { ExecutionTimeline } from "../chat/ExecutionTimeline";
import { TaskHeader } from "../chat/TaskHeader";

export function MainTaskArea({
  task,
  state,
  busy,
  pollPaused,
  onRun,
  onApprove,
  onReject,
  onNewTask,
  onOpenReport,
  onClearDisplay,
  onTogglePolling
}: {
  task?: WorkspaceTask;
  state: TaskState;
  busy: boolean;
  pollPaused: boolean;
  onRun: (prompt: string) => Promise<void>;
  onApprove: () => void;
  onReject: () => void;
  onNewTask: () => void;
  onOpenReport: () => void;
  onClearDisplay: () => void;
  onTogglePolling: () => void;
}) {
  if (!task) return <EmptyTask onNewTask={onNewTask} />;

  return (
    <main className="main-task-area">
      <TaskHeader
        task={task}
        state={state}
        selectedSkills={state.selected_skills || task.selected_skills || []}
        onNewTask={onNewTask}
        onOpenReport={onOpenReport}
        onClearDisplay={onClearDisplay}
      />
      <section className="timeline-scroll">
        {state.pending_approval && (
          <div className="inline-approval">
            <strong>{state.pending_approval.tool_name}</strong>
            <span>{state.pending_approval.args_summary}</span>
            <div>
              <button className="secondary-button" type="button" onClick={onReject}>
                Deny
              </button>
              <button className="primary-button" type="button" onClick={onApprove}>
                Allow
              </button>
            </div>
          </div>
        )}
        <ExecutionTimeline task={task} state={state} />
      </section>
      <Composer
        busy={busy}
        waitingApproval={state.status === "waiting_approval"}
        legacySnapshot={state.legacy_snapshot || task.legacy_snapshot}
        selectedSkills={state.selected_skills || task.selected_skills || []}
        onSubmit={onRun}
        pollPaused={pollPaused}
        onTogglePolling={onTogglePolling}
      />
      {state.status === "waiting_approval" && state.pending_approval && (
        <ApprovalDialog approval={state.pending_approval} onApprove={onApprove} onReject={onReject} />
      )}
    </main>
  );
}
