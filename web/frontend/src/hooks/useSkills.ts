import { useCallback, useEffect, useState } from "react";
import { client } from "../api/client";
import type { SkillRecord } from "../api/types";

export function useSkills() {
  const [skills, setSkills] = useState<SkillRecord[]>([]);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");

  const refreshSkills = useCallback(
    async (signal?: AbortSignal) => {
      const data = await client.listSkills(query, signal);
      setSkills((current) => (JSON.stringify(current) === JSON.stringify(data.items) ? current : data.items));
      setError("");
    },
    [query]
  );

  useEffect(() => {
    const controller = new AbortController();
    refreshSkills(controller.signal).catch((reason) => {
      if (reason.name !== "AbortError") setError(reason.message);
    });
    return () => controller.abort();
  }, [refreshSkills]);

  const createSkill = useCallback(
    async (slug: string, title: string, content: string) => {
      await client.createSkill({ slug, title, content });
      await refreshSkills();
    },
    [refreshSkills]
  );

  const updateSkill = useCallback(
    async (slug: string, content: string) => {
      await client.updateSkill(slug, { content });
      await refreshSkills();
    },
    [refreshSkills]
  );

  const deleteSkill = useCallback(
    async (slug: string) => {
      if (!window.confirm(`Delete skill "${slug}"?`)) return;
      await client.deleteSkill(slug);
      await refreshSkills();
    },
    [refreshSkills]
  );

  return {
    skills,
    query,
    setQuery,
    refreshSkills,
    createSkill,
    updateSkill,
    deleteSkill,
    error
  };
}
