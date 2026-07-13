import { useCallback, useEffect, useRef, useState } from "react";
import { client } from "../api/client";
import { emptyTaskState, type TaskState } from "../api/types";

function isBusy(status: TaskState["status"]) {
  return status === "running" || status === "waiting_approval";
}

export function useTaskPolling(taskId: string | null, paused: boolean) {
  const [task, setTask] = useState<TaskState>(emptyTaskState);
  const [connection, setConnection] = useState<"connected" | "disconnected">("connected");
  const [error, setError] = useState("");
  const requestSeq = useRef(0);
  const lastJsonRef = useRef("");

  const refreshTask = useCallback(
    async (signal?: AbortSignal) => {
      const requestId = ++requestSeq.current;
      const next = taskId ? await client.getTaskStatus(taskId, signal) : await client.getTask(signal);
      if (requestId !== requestSeq.current) return next;
      const nextJson = JSON.stringify(next);
      if (lastJsonRef.current !== nextJson) {
        lastJsonRef.current = nextJson;
        setTask(next);
      }
      setConnection("connected");
      setError("");
      return next;
    },
    [taskId]
  );

  useEffect(() => {
    lastJsonRef.current = "";
    setTask(emptyTaskState);
    const controller = new AbortController();
    refreshTask(controller.signal).catch((reason) => {
      if (reason.name !== "AbortError") {
        setConnection("disconnected");
        setError(reason.message);
      }
    });
    return () => controller.abort();
  }, [refreshTask]);

  useEffect(() => {
    if (paused) return;
    const intervalMs = isBusy(task.status) ? 1500 : 6000;
    const timer = window.setInterval(() => {
      const controller = new AbortController();
      refreshTask(controller.signal).catch((reason) => {
        if (reason.name !== "AbortError") {
          setConnection("disconnected");
          setError(reason.message);
        }
      });
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [paused, refreshTask, task.status]);

  return { task, refreshTask, connection, error, busy: isBusy(task.status) };
}
