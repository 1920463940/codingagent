import { useCallback, useEffect, useState } from "react";
import { client } from "../api/client";
import type { TerminalEntry } from "../api/types";

export function useTerminal(taskId: string | null, refreshKey: string) {
  const [items, setItems] = useState<TerminalEntry[]>([]);
  const [autoScroll, setAutoScroll] = useState(true);
  const [error, setError] = useState("");

  const refreshTerminal = useCallback(
    async (signal?: AbortSignal) => {
      if (!taskId) {
        setItems([]);
        return;
      }
      const next = await client.getTaskTerminal(taskId, signal);
      setItems((current) => (JSON.stringify(current) === JSON.stringify(next.items) ? current : next.items));
      setError("");
    },
    [taskId]
  );

  useEffect(() => {
    const controller = new AbortController();
    refreshTerminal(controller.signal).catch((reason) => {
      if (reason.name !== "AbortError") setError(reason.message);
    });
    return () => controller.abort();
  }, [refreshTerminal, refreshKey]);

  return {
    items,
    setItems,
    autoScroll,
    setAutoScroll,
    refreshTerminal,
    error
  };
}
