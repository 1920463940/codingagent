import { useCallback, useEffect, useState } from "react";
import { client } from "../api/client";
import type { ContextResponse } from "../api/types";

export type InspectorData = {
  trace: string;
  changes: string;
  context: ContextResponse;
  report: string;
};

const emptyInspector: InspectorData = {
  trace: "",
  changes: "",
  context: { overview: "", detail: "" },
  report: ""
};

export function useInspector(taskId: string | null, refreshKey: string) {
  const [data, setData] = useState<InspectorData>(emptyInspector);
  const [error, setError] = useState("");

  const refreshInspector = useCallback(
    async (signal?: AbortSignal) => {
      if (!taskId) {
        setData(emptyInspector);
        return;
      }
      const [trace, changes, context, report] = await Promise.all([
        client.getTaskTrace(taskId, signal),
        client.getTaskChanges(taskId, signal),
        client.getTaskContext(taskId, signal),
        client.getTaskReport(taskId, signal)
      ]);
      setData((current) => {
        const next = {
          trace: trace.text,
          changes: changes.text,
          context,
          report: report.text
        };
        return JSON.stringify(current) === JSON.stringify(next) ? current : next;
      });
      setError("");
    },
    [taskId]
  );

  useEffect(() => {
    const controller = new AbortController();
    refreshInspector(controller.signal).catch((reason) => {
      if (reason.name !== "AbortError") setError(reason.message);
    });
    return () => controller.abort();
  }, [refreshInspector, refreshKey]);

  return { data, refreshInspector, error };
}
