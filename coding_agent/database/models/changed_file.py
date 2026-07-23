"""Changed file ORM model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from coding_agent.database.base import Base
from coding_agent.database.models.common import new_uuid, utc_now


class ChangedFile(Base):
    __tablename__ = "changed_files"
    __table_args__ = (
        Index("ix_changed_files_change_set_id", "change_set_id"),
        Index("ix_changed_files_path", "path", mysql_length=191),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    change_set_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "change_sets.id",
            name="fk_changed_files_change_set_id_change_sets",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    before_content: Mapped[str | None] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    after_content: Mapped[str | None] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    diff_text: Mapped[str | None] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
