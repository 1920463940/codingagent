import { CheckCircle2, Circle, Loader2, OctagonPause, ShieldAlert, XCircle } from "lucide-react";
import type { TaskStatus } from "../../api/types";

const labels: Record<TaskStatus, string> = {
  idle: "Idle",
  running: "Running",
  waiting_approval: "Approval",
  completed: "Done",
  failed: "Failed",
  interrupted: "Interrupted"
};

export function TaskStatusBadge({ status, compact = false }: { status: TaskStatus; compact?: boolean }) {
  const icon =
    status === "running" ? (
      <Loader2 className="spin" size={14} />
    ) : status === "waiting_approval" ? (
      <ShieldAlert size={14} />
    ) : status === "completed" ? (
      <CheckCircle2 size={14} />
    ) : status === "failed" ? (
      <XCircle size={14} />
    ) : status === "interrupted" ? (
      <OctagonPause size={14} />
    ) : (
      <Circle size={14} />
    );

  return (
    <span className={`status-badge status-${status}`} title={labels[status]}>
      {icon}
      {!compact && <span>{labels[status]}</span>}
    </span>
  );
}
