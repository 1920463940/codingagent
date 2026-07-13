import { Check, ShieldAlert, X } from "lucide-react";
import type { PendingApproval } from "../../api/types";

export function ApprovalDialog({
  approval,
  onApprove,
  onReject
}: {
  approval: PendingApproval;
  onApprove: () => void;
  onReject: () => void;
}) {
  return (
    <div className="modal-backdrop">
      <section className="approval-modal" role="dialog" aria-modal="true" aria-labelledby="approval-title">
        <div className="section-title">
          <ShieldAlert size={18} />
          <span id="approval-title">Write approval required</span>
        </div>
        <h3>{approval.tool_name}</h3>
        <p className="risk-copy">
          This write can change workspace files. Approval continues the existing Agent callback; it does not run a
          frontend write.
        </p>
        <pre>{approval.args_summary}</pre>
        <div className="modal-actions">
          <button className="secondary-button" type="button" onClick={onReject}>
            <X size={16} />
            Deny
          </button>
          <button className="primary-button" type="button" onClick={onApprove}>
            <Check size={16} />
            Allow
          </button>
        </div>
      </section>
    </div>
  );
}
