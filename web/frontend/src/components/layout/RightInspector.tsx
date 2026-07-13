import { Brain, FileText, GitCompare, History, MemoryStick, ScrollText } from "lucide-react";
import type { ReactNode } from "react";
import type { ContextResponse, SkillRecord } from "../../api/types";
import { ContextPanel } from "../inspector/ContextPanel";
import { DiffPanel } from "../inspector/DiffPanel";
import { MemoryPanel } from "../inspector/MemoryPanel";
import { ReportPanel } from "../inspector/ReportPanel";
import { SkillsPanel } from "../inspector/SkillsPanel";
import { TracePanel } from "../inspector/TracePanel";

export type InspectorTab = "trace" | "changes" | "context" | "memory" | "skills" | "report";

export function RightInspector({
  open,
  activeTab,
  trace,
  changes,
  context,
  report,
  skills,
  skillQuery,
  selectedSkills,
  onTab,
  onRollback,
  onSkillQuery,
  onCreateSkill,
  onUpdateSkill,
  onDeleteSkill,
  onToggleSkill
}: {
  open: boolean;
  activeTab: InspectorTab;
  trace: string;
  changes: string;
  context: ContextResponse;
  report: string;
  skills: SkillRecord[];
  skillQuery: string;
  selectedSkills: string[];
  onTab: (tab: InspectorTab) => void;
  onRollback: () => void;
  onSkillQuery: (value: string) => void;
  onCreateSkill: (slug: string, title: string, content: string) => Promise<void>;
  onUpdateSkill: (slug: string, content: string) => Promise<void>;
  onDeleteSkill: (slug: string) => Promise<void>;
  onToggleSkill: (slug: string) => void;
}) {
  const tabs: { key: InspectorTab; label: string; icon: ReactNode }[] = [
    { key: "trace", label: "Trace", icon: <History size={15} /> },
    { key: "changes", label: "Diff", icon: <GitCompare size={15} /> },
    { key: "context", label: "Context", icon: <FileText size={15} /> },
    { key: "memory", label: "Memory", icon: <MemoryStick size={15} /> },
    { key: "skills", label: "Skills", icon: <Brain size={15} /> },
    { key: "report", label: "Report", icon: <ScrollText size={15} /> }
  ];

  return (
    <aside className={`right-inspector ${open ? "" : "collapsed"}`}>
      <nav className="inspector-tabs" aria-label="Inspector panels">
        {tabs.map((tab) => (
          <button key={tab.key} className={activeTab === tab.key ? "selected" : ""} type="button" onClick={() => onTab(tab.key)}>
            {tab.icon}
            <span>{tab.label}</span>
          </button>
        ))}
      </nav>
      <div className="inspector-body">
        {activeTab === "trace" && <TracePanel text={trace} />}
        {activeTab === "changes" && <DiffPanel text={changes} onRollback={onRollback} />}
        {activeTab === "context" && <ContextPanel context={context} />}
        {activeTab === "memory" && <MemoryPanel />}
        {activeTab === "skills" && (
          <SkillsPanel
            skills={skills}
            query={skillQuery}
            selected={selectedSkills}
            onQuery={onSkillQuery}
            onCreate={onCreateSkill}
            onUpdate={onUpdateSkill}
            onDelete={onDeleteSkill}
            onToggle={onToggleSkill}
          />
        )}
        {activeTab === "report" && <ReportPanel text={report} />}
      </div>
    </aside>
  );
}
