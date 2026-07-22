"""Repository-local instruction-only skill storage for the Web UI."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from web.backend.schemas import SkillRecord

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_SKILL_CHARS = 20000


class SkillStoreError(ValueError):
    """Raised when a requested skill operation is outside the safe boundary."""


class SkillStore:
    """Manage `.agents/skills/<slug>/SKILL.md` instruction files only."""

    def __init__(self, root: str | Path = ".agents/skills") -> None:
        self.root = Path(root)

    def list_skills(self, query: str = "") -> list[SkillRecord]:
        if not self.root.exists():
            return []
        normalized_query = query.casefold().strip()
        records: list[SkillRecord] = []
        for skill_file in sorted(self.root.glob("*/SKILL.md")):
            slug = skill_file.parent.name
            if not SLUG_RE.fullmatch(slug):
                continue
            record = self._read_record(slug, include_content=True)
            if normalized_query:
                haystack = f"{record.slug} {record.title} {record.content}".casefold()
                if normalized_query not in haystack:
                    continue
            records.append(record)
        records.sort(key=lambda item: item.updated_at or "", reverse=True)
        return records

    def get_skill(self, slug: str) -> SkillRecord:
        return self._read_record(self._validate_slug(slug), include_content=True)

    def create_skill(self, slug: str, content: str = "", title: str | None = None) -> SkillRecord:
        safe_slug = self._validate_slug(slug)
        path = self._skill_file(safe_slug)
        if path.exists():
            raise SkillStoreError(f"skill already exists: {safe_slug}")
        return self._write_record(safe_slug, content=content, title=title)

    def update_skill(
        self, slug: str, content: str | None = None, title: str | None = None
    ) -> SkillRecord:
        safe_slug = self._validate_slug(slug)
        current = self._read_record(safe_slug, include_content=True)
        next_content = current.content if content is None else content
        next_title = current.title if title is None else title
        return self._write_record(safe_slug, content=next_content, title=next_title)

    def delete_skill(self, slug: str) -> bool:
        safe_slug = self._validate_slug(slug)
        path = self._skill_file(safe_slug)
        if not path.exists():
            return False
        path.unlink()
        try:
            path.parent.rmdir()
        except OSError:
            pass
        return True

    def _validate_slug(self, slug: str) -> str:
        normalized = str(slug).strip().casefold()
        if not SLUG_RE.fullmatch(normalized):
            raise SkillStoreError(
                "skill slug must use lowercase letters, numbers, hyphen, or underscore"
            )
        return normalized

    def _skill_file(self, slug: str) -> Path:
        path = (self.root / slug / "SKILL.md").resolve()
        root = self.root.resolve()
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise SkillStoreError("skill path escaped the skill root") from exc
        return path

    def _read_record(self, slug: str, include_content: bool = False) -> SkillRecord:
        safe_slug = self._validate_slug(slug)
        path = self._skill_file(safe_slug)
        if not path.exists():
            raise FileNotFoundError(f"skill not found: {safe_slug}")
        content = path.read_text(encoding="utf-8")
        return SkillRecord(
            slug=safe_slug,
            title=self._title_from_content(content, fallback=safe_slug),
            content=content if include_content else "",
            updated_at=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(
                timespec="seconds"
            ),
        )

    def _write_record(self, slug: str, content: str, title: str | None = None) -> SkillRecord:
        if len(content) > MAX_SKILL_CHARS:
            raise SkillStoreError(f"skill content is too long; max {MAX_SKILL_CHARS} characters")
        safe_slug = self._validate_slug(slug)
        path = self._skill_file(safe_slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        normalized = content.strip()
        if not normalized:
            normalized = f"# {title or safe_slug}\n\nDescribe how this instruction-only skill should guide the agent.\n"
        elif title and not normalized.lstrip().startswith("#"):
            normalized = f"# {title}\n\n{normalized}"
        path.write_text(normalized.rstrip() + "\n", encoding="utf-8")
        return self._read_record(safe_slug, include_content=True)

    @staticmethod
    def _title_from_content(content: str, fallback: str) -> str:
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                return stripped.lstrip("#").strip() or fallback
            if stripped:
                return stripped[:80]
        return fallback
