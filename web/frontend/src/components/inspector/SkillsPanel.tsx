import { Check, Plus, Save, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import type { SkillRecord } from "../../api/types";

export function SkillsPanel({
  skills,
  query,
  selected,
  onQuery,
  onCreate,
  onUpdate,
  onDelete,
  onToggle
}: {
  skills: SkillRecord[];
  query: string;
  selected: string[];
  onQuery: (value: string) => void;
  onCreate: (slug: string, title: string, content: string) => Promise<void>;
  onUpdate: (slug: string, content: string) => Promise<void>;
  onDelete: (slug: string) => Promise<void>;
  onToggle: (slug: string) => void;
}) {
  const [slug, setSlug] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const current = skills.find((skill) => skill.slug === editing);

  return (
    <div className="skills-panel">
      <label className="search-box">
        <Search size={15} />
        <input value={query} onChange={(event) => onQuery(event.target.value)} placeholder="Search skills" />
      </label>
      <div className="skill-create">
        <input value={slug} onChange={(event) => setSlug(event.target.value)} placeholder="skill-slug" />
        <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Title" />
        <textarea value={content} onChange={(event) => setContent(event.target.value)} placeholder="# Skill\n\nInstructions only." />
        <button
          className="primary-button"
          type="button"
          onClick={() =>
            onCreate(slug, title, content).then(() => {
              setSlug("");
              setTitle("");
              setContent("");
            })
          }
        >
          <Plus size={15} />
          Create
        </button>
      </div>
      <div className="record-list">
        {skills.map((skill) => (
          <article className="record-item skill-item" key={skill.slug}>
            <div>
              <strong>{skill.title}</strong>
              <small>{skill.slug}</small>
              {editing === skill.slug ? (
                <textarea value={content} onChange={(event) => setContent(event.target.value)} />
              ) : (
                <pre>{skill.content || "No content."}</pre>
              )}
            </div>
            <div className="vertical-actions">
              <button className="icon-button" type="button" aria-label={`Select ${skill.slug}`} onClick={() => onToggle(skill.slug)}>
                <Check size={15} className={selected.includes(skill.slug) ? "selected-icon" : ""} />
              </button>
              <button
                className="icon-button"
                type="button"
                aria-label={`Edit ${skill.slug}`}
                onClick={() => {
                  setEditing(skill.slug);
                  setContent(skill.content);
                }}
              >
                <Save size={15} />
              </button>
              {editing === skill.slug && (
                <button
                  className="ghost-button"
                  type="button"
                  onClick={() => onUpdate(skill.slug, content).then(() => setEditing(null))}
                >
                  Save
                </button>
              )}
              <button className="icon-button" type="button" aria-label={`Delete ${skill.slug}`} onClick={() => onDelete(skill.slug)}>
                <Trash2 size={15} />
              </button>
            </div>
          </article>
        ))}
        {!skills.length && <div className="empty-state">No repository skills yet.</div>}
      </div>
      {current && <span className="sr-only">Editing {current.slug}</span>}
    </div>
  );
}
