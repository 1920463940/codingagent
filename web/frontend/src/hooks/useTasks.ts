import { useCallback, useEffect, useRef, useState } from "react";
import { client } from "../api/client";
import type { TaskListResponse, WorkspaceTask } from "../api/types";

const emptyTasks: TaskListResponse = { active_task_id: null, items: [] };
const currentConversationKey = "codingAgent.currentConversationId";

function readCurrentConversationId() {
  try {
    return window.localStorage.getItem(currentConversationKey);
  } catch {
    return null;
  }
}

function writeCurrentConversationId(taskId: string | null) {
  try {
    if (taskId) window.localStorage.setItem(currentConversationKey, taskId);
    else window.localStorage.removeItem(currentConversationKey);
  } catch {
    // Ignore unavailable browser storage.
  }
}

export function useTasks() {
  const [tasks, setTasks] = useState<TaskListResponse>(emptyTasks);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(() => readCurrentConversationId());
  const [error, setError] = useState("");
  const lastJsonRef = useRef("");

  const refreshTasks = useCallback(async (signal?: AbortSignal) => {
    const next = await client.listTasks(signal);
    const nextJson = JSON.stringify(next);
    if (lastJsonRef.current !== nextJson) {
      lastJsonRef.current = nextJson;
      setTasks(next);
    }
    setSelectedTaskId((current) => {
      const ids = new Set(next.items.map((item) => item.id));
      const stored = readCurrentConversationId();
      const preferred =
        (current && ids.has(current) && current) ||
        (stored && ids.has(stored) && stored) ||
        (next.active_task_id && ids.has(next.active_task_id) && next.active_task_id) ||
        next.items[0]?.id ||
        null;
      writeCurrentConversationId(preferred);
      return preferred;
    });
    setError("");
    return next;
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    refreshTasks(controller.signal).catch((reason) => {
      if (reason.name !== "AbortError") setError(reason.message);
    });
    return () => controller.abort();
  }, [refreshTasks]);

  const createTask = useCallback(async () => {
    const task = await client.createTask("New task");
    setSelectedTaskId(task.id);
    writeCurrentConversationId(task.id);
    await refreshTasks();
    return task;
  }, [refreshTasks]);

  const renameTask = useCallback(
    async (taskId: string, title: string) => {
      await client.updateTask(taskId, { title });
      await refreshTasks();
    },
    [refreshTasks]
  );

  const updateTaskSkills = useCallback(
    async (taskId: string, selected_skills: string[]) => {
      await client.updateTaskSkills(taskId, selected_skills);
      await refreshTasks();
    },
    [refreshTasks]
  );

  const deleteTask = useCallback(
    async (task: WorkspaceTask) => {
      if (task.status === "running" || task.status === "waiting_approval") {
        throw new Error("Running or waiting approval tasks cannot be deleted.");
      }
      if (!window.confirm(`Delete task "${task.title}"?`)) return;
      await client.deleteTask(task.id);
      setSelectedTaskId((current) => {
        const next = current === task.id ? null : current;
        writeCurrentConversationId(next);
        return next;
      });
      await refreshTasks();
    },
    [refreshTasks]
  );

  const runTask = useCallback(
    async (taskId: string, prompt: string) => {
      await client.runTask(taskId, prompt);
      setSelectedTaskId(taskId);
      writeCurrentConversationId(taskId);
      await refreshTasks();
    },
    [refreshTasks]
  );

  return {
    tasks,
    selectedTaskId,
    setSelectedTaskId: (taskId: string | null) => {
      writeCurrentConversationId(taskId);
      setSelectedTaskId(taskId);
    },
    refreshTasks,
    createTask,
    renameTask,
    updateTaskSkills,
    deleteTask,
    runTask,
    error
  };
}
