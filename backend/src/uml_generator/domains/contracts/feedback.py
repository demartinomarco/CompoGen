"""Gateway (M5) DTOs: feedback, users and saved generations/evaluations."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import Field

from uml_generator.domains.contracts.common import ContractModel
from uml_generator.domains.contracts.generation import GenerationRecord


class FeedbackTargetType(str, Enum):
    GENERATION = "generation"
    EVALUATION = "evaluation"


class FeedbackRating(str, Enum):
    UP = "up"
    DOWN = "down"


class FeedbackCreate(ContractModel):
    target_type: FeedbackTargetType
    target_id: str
    rating: FeedbackRating
    comment: str | None = Field(default=None, max_length=4000)


class Feedback(FeedbackCreate):
    id: str
    user_id: str
    created_at: datetime


# --- users / auth -----------------------------------------------------------------------------------


class Credentials(ContractModel):
    """Body of ``POST /v1/auth/login`` and ``POST /v1/auth/register``."""

    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=256)


class PasswordChange(ContractModel):
    """Own password change (``current_password`` required) or admin reset (ignored)."""

    current_password: str | None = None
    new_password: str = Field(min_length=8, max_length=256)


class UserPublic(ContractModel):
    id: str
    username: str
    is_admin: bool
    is_authorized: bool
    created_at: datetime
    last_login: datetime | None = None


class UserUpdate(ContractModel):
    """Admin actions on a user (authorize/revoke, make/unmake admin)."""

    is_authorized: bool | None = None
    is_admin: bool | None = None


class SessionInfo(ContractModel):
    """Response of ``GET /v1/auth/me``; ``user`` is None for anonymous sessions."""

    user: UserPublic | None = None
    can_save: bool = Field(description="False for anonymous and unauthorized users.")


# --- saved data ---------------------------------------------------------------------------------------


class GenerationSave(ContractModel):
    """Save a generation record (``POST /v1/generations``); the record comes from the generation service."""

    name: str = Field(min_length=1, max_length=200)
    record_id: str | None = Field(default=None, description="Id of a cached record, if the gateway keeps one.")
    record: GenerationRecord | None = Field(default=None, description="Full record when not cached.")


class GenerationSummary(ContractModel):
    id: str
    name: str
    created_at: datetime
    model: str
    source_item_id: str | None = None


class GenerationListQuery(ContractModel):
    sort: Literal["date", "title"] = "date"
    order: Literal["asc", "desc"] = "desc"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
