"""SQLAlchemy 2 models of the gateway database (PLAN M5.1).

Portable between PostgreSQL (production: JSON columns are JSONB) and SQLite (tests). Ids of
user-owned rows are UUID strings; dataset rows use their natural ids (``DatasetItem.make_item_id``).

The schema is created by the Alembic migrations in ``gateway/migrations`` (``tests/m5_db_test.py`` checks
that the migrations and these models agree).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class UTCDateTime(TypeDecorator):
    """Timezone-aware datetimes stored in UTC; SQLite's naive values are read back as UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# --- users and sessions ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    last_login: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    sessions: Mapped[list["AuthSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def effective_admin(self) -> bool:
        """Admin rights need both flags: revoking an admin's authorization also suspends the rights."""
        return self.is_admin and self.is_authorized


class AuthSession(Base):
    """Server-side session; only an HMAC/SHA-256 hash of the opaque token is stored."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")


# --- datasets (seeded from resources/data) ----------------------------------------------------------


class Dataset(Base):
    __tablename__ = "datasets"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class DatasetItemRow(Base):
    __tablename__ = "dataset_items"

    id: Mapped[str] = mapped_column(String(128), primary_key=True, doc="`<dataset>_<item>`")
    dataset: Mapped[str] = mapped_column(
        String(64), ForeignKey("datasets.name", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    specification: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSONType, nullable=False, default=dict)

    diagrams: Mapped[list["DiagramRow"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", passive_deletes=True,
        order_by="DiagramRow.diagram_id",
    )


class DiagramRow(Base):
    __tablename__ = "diagrams"
    __table_args__ = (UniqueConstraint("item_id", "diagram_id", name="uq_diagrams_item_id_diagram_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    item_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("dataset_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    diagram_id: Mapped[str] = mapped_column(String(64), nullable=False, doc="`v<N>_<tag>`")
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    tag: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSONType, nullable=False, default=dict)

    item: Mapped[DatasetItemRow] = relationship(back_populates="diagrams")


# --- saved data -------------------------------------------------------------------------------------


class GenerationRow(Base):
    """A saved ``GenerationRecord`` (all fields needed to reproduce it) plus a user-given name."""

    __tablename__ = "generations"
    __table_args__ = (Index("ix_generations_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    record_id: Mapped[str | None] = mapped_column(String(128), nullable=True, doc="Id given by the generation service.")
    specification: Mapped[str] = mapped_column(Text, nullable=False)
    source_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    model_host: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    model_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType, nullable=True, doc="Catalog capabilities of the model when the record was saved."
    )
    resolved_config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    adjustments: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    rendered_prompt: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    examples: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    excluded_item_ids: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    trace: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    diagram: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    best_effort: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    output_rule: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="Agentic runs: the rule that chose the final output."
    )
    stop_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    generation_info: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    timings: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    token_usage: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    code_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    template_hashes: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    index_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow)


class EvaluationRow(Base):
    """A saved ``EvaluationReport``, standalone or linked to a saved generation."""

    __tablename__ = "evaluations"
    __table_args__ = (Index("ix_evaluations_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    generation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("generations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    report_id: Mapped[str | None] = mapped_column(String(128), nullable=True, doc="Id given by the evaluation service.")
    candidate: Mapped[str] = mapped_column(Text, nullable=False)
    specification: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reference_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reference_diagram_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reference_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, doc="The EvaluationRequest.")
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, doc="Metric results.")
    calibration_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class FeedbackRow(Base):
    """Thumbs up/down + comment on a generation or evaluation.

    ``target_id`` is what the client sent; ``generation_id`` / ``evaluation_id`` link it when the target is
    a saved row of the same user. ``snapshot`` keeps the configuration the feedback refers to, so it
    survives the deletion of the target (and covers unsaved targets).
    """

    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[str] = mapped_column(String(128), nullable=False)
    generation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("generations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    evaluation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evaluations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    rating: Mapped[str] = mapped_column(String(8), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
