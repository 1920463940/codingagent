import { Send, Square } from "lucide-react";
import { KeyboardEvent, useState } from "react";

export function Composer({
  busy,
  waitingApproval,
  legacySnapshot,
  selectedSkills,
  onSubmit,
  pollPaused,
  onTogglePolling
}: {
  busy: boolean;
  waitingApproval: boolean;
  legacySnapshot: boolean;
  selectedSkills: string[];
  onSubmit: (text: string) => Promise<void>;
  pollPaused: boolean;
  onTogglePolling: () => void;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);

  const disabled = busy || waitingApproval || legacySnapshot || sending;
  const send = async () => {
    const clean = text.trim();
    if (!clean || disabled) return;
    setSending(true);
    try {
      await onSubmit(clean);
      setText("");
    } finally {
      setSending(false);
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send().catch(() => undefined);
    }
  };

  return (
    <footer className="composer">
      <div className="composer-skills">
        {selectedSkills.length ? selectedSkills.map((skill) => <span key={skill}>{skill}</span>) : <span>No skill selected</span>}
      </div>
      <textarea
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
        disabled={disabled}
        placeholder={
          legacySnapshot
            ? "This legacy snapshot has no recoverable AgentSession context."
            : waitingApproval
              ? "Resolve the write approval before sending another task."
              : "Describe the coding task..."
        }
      />
      <div className="composer-actions">
        <span>{busy ? "Agent is busy" : "Enter sends · Shift+Enter adds a line"}</span>
        <button className="ghost-button" type="button" onClick={onTogglePolling}>
          <Square size={14} />
          {pollPaused ? "Resume polling" : "Pause polling"}
        </button>
        <button className="primary-button" type="button" disabled={!text.trim() || disabled} onClick={() => send()}>
          <Send size={15} />
          Send
        </button>
      </div>
    </footer>
  );
}
