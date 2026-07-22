"""Change set ORM model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from coding_agent.database.base import Base
from coding_agent.database.models.common import new_uuid, utc_now


class ChangeSet(Base):
    __tablename__ = "change_sets"
    __table_args__ = (
        Index("ix_change_sets_task_id", "task_id"),
        Index("ix_change_sets_status", "status"),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    task_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tasks.id", name="fk_change_sets_task_id_tasks", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
