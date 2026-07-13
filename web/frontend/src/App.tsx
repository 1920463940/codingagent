import { useEffect, useMemo, useState } from "react";
import { client } from "./api/client";
import { WorkspaceShell } from "./components/layout/WorkspaceShell";
import { WorkspaceHeader } from "./components/layout/WorkspaceHeader";
import { LeftTaskSidebar } from "./components/layout/LeftTaskSidebar";
import { MainTaskArea } from "./components/layout/MainTaskArea";
import { RightInspector, type InspectorTab } from "./components/layout/RightInspector";
import { TerminalPanel } from "./components/terminal/TerminalPanel";
import { useInspector } from "./hooks/useInspector";
import { useSkills } from "./hooks/useSkills";
import { useTaskPolling } from "./hooks/useTaskPolling";
import { useTasks } from "./hooks/useTasks";
import { useTerminal } from "./hooks/useTerminal";
import type { WorkspaceTask } from "./api/types";

const layoutKeys = {
  leftOpen: "codingAgent.layout.leftOpen",
  rightOpen: "codingAgent.layout.rightOpen",
  terminalOpen: "codingAgent.layout.terminalOpen"
};

function readStoredBool(key: string, fallback: boolean) {
  try {
    const value = window.localStorage.getItem(key);
    if (value === "true") return true;
    if (value === "false") return false;
  } catch {
    return fallback;
  }
  return fallback;
}

function writeStoredBool(key: string, value: boolean) {
  try {
    window.localStorage.setItem(key, String(value));
  } catch {
    // Ignore unavailable browser storage.
  }
}

export default function App() {
  const {
    tasks,
    selectedTaskId,
    setSelectedTaskId,
    refreshTasks,
    createTask,
    renameTask,
    updateTaskSkills,
    deleteTask,
    runTask,
    error: taskListError
  } = useTasks();
  const [pollPaused, setPollPaused] = useState(false);
  const { task, refreshTask, connection, error: taskError, busy } = useTaskPolling(selectedTaskId, pollPaused);
  const refreshKey = `${task.status}:${task.updated_at || ""}:${task.tool_outputs.length}`;
  const { data: inspector, refreshInspector } = useInspector(selectedTaskId, refreshKey);
  const terminal = useTerminal(selectedTaskId, refreshKey);
  const skills = useSkills();
  const [leftOpen, setLeftOpen] = useState(() => readStoredBool(layoutKeys.leftOpen, true));
  const [rightOpen, setRightOpen] = useState(() => readStoredBool(layoutKeys.rightOpen, true));
  const [terminalOpen, setTerminalOpen] = useState(() => readStoredBool(layoutKeys.terminalOpen, true));
  const [terminalHeight, setTerminalHeight] = useState(230);
  const [activeInspector, setActiveInspector] = useState<InspectorTab>("trace");
  const [notice, setNotice] = useState("");
  const [searchFocusToken, setSearchFocusToken] = useState(0);

  const currentTask = useMemo(
    () => tasks.items.find((item) => item.id === selectedTaskId) || tasks.items[0],
    [selectedTaskId, tasks.items]
  );
  const selectedSkills = task.selected_skills?.length ? task.selected_skills : currentTask?.selected_skills || [];

  useEffect(() => {
    if (task.status) {
      refreshTasks().catch(() => undefined);
    }
  }, [refreshTasks, task.status, task.updated_at]);

  useEffect(() => {
    writeStoredBool(layoutKeys.leftOpen, leftOpen);
  }, [leftOpen]);

  useEffect(() => {
    writeStoredBool(layoutKeys.rightOpen, rightOpen);
  }, [rightOpen]);

  useEffect(() => {
    writeStoredBool(layoutKeys.terminalOpen, terminalOpen);
  }, [terminalOpen]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const mod = event.ctrlKey || event.metaKey;
      if (!mod) {
        if (event.key === "Escape") {
          setRightOpen(false);
          setLeftOpen((value) => (window.innerWidth < 960 ? false : value));
        }
        return;
      }
      if (event.key.toLowerCase() === "n") {
        event.preventDefault();
        createTask().catch((reason) => setNotice(reason.message));
      } else if (event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchFocusToken((value) => value + 1);
        setLeftOpen(true);
      } else if (event.key.toLowerCase() === "j") {
        event.preventDefault();
        setTerminalOpen((value) => !value);
      } else if (event.shiftKey && event.key.toLowerCase() === "i") {
        event.preventDefault();
        setRightOpen((value) => !value);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [createTask]);

  const createAndSelectTask = async () => {
    try {
      setNotice("");
      const created = await createTask();
      setSelectedTaskId(created.id);
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    }
  };

  const rename = async (workspaceTask: WorkspaceTask) => {
    const title = window.prompt("Rename task", workspaceTask.title);
    if (!title) return;
    await renameTask(workspaceTask.id, title).catch((reason) => setNotice(reason.message));
  };

  const run = async (prompt: string) => {
    setNotice("");
    let taskId = selectedTaskId;
    if (!taskId) {
      const created = await createTask();
      taskId = created.id;
    }
    await runTask(taskId, prompt);
    await refreshTask();
  };

  const approve = async (approved: boolean) => {
    if (!selectedTaskId) return;
    setNotice("");
    try {
      await client.approveTask(selectedTaskId, approved);
      await refreshTask();
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : String(reason));
    }
  };

  const rollback = async () => {
    if (!window.confirm("Rollback the latest Agent change set for the current session?")) return;
    const result = await client.rollback();
    setNotice(result.text);
    await refreshInspector();
    await terminal.refreshTerminal();
  };

  const toggleSkill = async (slug: string) => {
    if (!currentTask) return;
    const next = selectedSkills.includes(slug) ? selectedSkills.filter((item) => item !== slug) : [...selectedSkills, slug];
    await updateTaskSkills(currentTask.id, next);
    await refreshTask();
  };

  const combinedNotice = notice || taskListError || taskError || skills.error || terminal.error;

  return (
    <WorkspaceShell
      leftOpen={leftOpen}
      rightOpen={rightOpen}
      terminalOpen={terminalOpen}
      header={
        <WorkspaceHeader
          status={connection === "disconnected" ? "disconnected" : task.status}
          connection={connection}
          workspaceName="codingAgent"
          branch="main"
          shortPath=".../codingAgent"
          modelName="Configured model"
          leftOpen={leftOpen}
          rightOpen={rightOpen}
          terminalOpen={terminalOpen}
          onToggleLeft={() => setLeftOpen((value) => !value)}
          onToggleRight={() => setRightOpen((value) => !value)}
          onToggleTerminal={() => setTerminalOpen((value) => !value)}
        />
      }
      left={
        <LeftTaskSidebar
          open={leftOpen}
          tasks={tasks.items}
          activeTaskId={currentTask?.id || null}
          focusToken={searchFocusToken}
          onToggle={() => setLeftOpen((value) => !value)}
          onCreateTask={createAndSelectTask}
          onOpenTask={setSelectedTaskId}
          onRenameTask={rename}
          onDeleteTask={(workspaceTask) => deleteTask(workspaceTask).catch((reason) => setNotice(reason.message))}
          onReportTask={(taskId) => {
            setSelectedTaskId(taskId);
            setActiveInspector("report");
            setRightOpen(true);
          }}
        />
      }
      main={
        <section className="center-workspace">
          {combinedNotice && <div className="notice">{combinedNotice}</div>}
          <MainTaskArea
            task={currentTask}
            state={task}
            busy={busy}
            pollPaused={pollPaused}
            onRun={run}
            onApprove={() => approve(true)}
            onReject={() => approve(false)}
            onNewTask={createAndSelectTask}
            onOpenReport={() => {
              setActiveInspector("report");
              setRightOpen(true);
            }}
            onClearDisplay={() => terminal.setItems([])}
            onTogglePolling={() => setPollPaused((value) => !value)}
          />
        </section>
      }
      right={
        <RightInspector
          open={rightOpen}
          activeTab={activeInspector}
          trace={inspector.trace}
          changes={inspector.changes}
          context={inspector.context}
          report={inspector.report}
          skills={skills.skills}
          skillQuery={skills.query}
          selectedSkills={selectedSkills}
          onTab={setActiveInspector}
          onRollback={rollback}
          onSkillQuery={skills.setQuery}
          onCreateSkill={skills.createSkill}
          onUpdateSkill={skills.updateSkill}
          onDeleteSkill={skills.deleteSkill}
          onToggleSkill={toggleSkill}
        />
      }
      terminal={
        <TerminalPanel
          taskTitle={currentTask?.title || ""}
          items={terminal.items}
          autoScroll={terminal.autoScroll}
          onAutoScroll={() => terminal.setAutoScroll((value) => !value)}
          onClear={() => terminal.setItems([])}
          height={terminalHeight}
          collapsed={!terminalOpen}
          onToggleCollapsed={() => setTerminalOpen((value) => !value)}
          onHeight={setTerminalHeight}
        />
      }
    />
  );
}
