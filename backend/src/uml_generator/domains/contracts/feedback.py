"""Gateway (M5) DTOs: feedback, users and saved generations/evaluations."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from uml_generator.domains.contracts.common import ContractModel
from uml_generator.domains.contracts.evaluation import EvaluationReport
from uml_generator.domains.contracts.generation import GenerationRecord


class FeedbackTargetType(str, Enum):
    GENERATION = "generation"
    EVALUATION = "evaluation"
    SEARCH = "search"


class FeedbackRating(str, Enum):
    UP = "up"
    DOWN = "down"


class FeedbackCreate(ContractModel):
    """Thumbs up/down on a generation, evaluation or search hit (logged-in, authorized users only).

    ``target_id`` is the id of a saved generation/evaluation of the user (the feedback is then linked to it
    and the gateway snapshots its configuration), or any client-side id of an unsaved result, in which case
    ``snapshot`` must carry what the feedback refers to (e.g. the resolved config and the diagram).
    A ``search`` target has no saved row: ``snapshot`` is required (query, mode, datasets, hit id, rank, score...).
    ``comment`` is accepted for backward compatibility only; the UI no longer sends it.
    """

    target_type: FeedbackTargetType
    target_id: str = Field(min_length=1, max_length=128)
    rating: FeedbackRating
    comment: str | None = Field(default=None, max_length=4000)
    snapshot: dict[str, Any] | None = Field(
        default=None, description="Configuration/result snapshot for unsaved targets (ignored for saved ones)."
    )


class Feedback(FeedbackCreate):
    id: str
    user_id: str
    created_at: datetime
    linked: bool = Field(default=False, description="The target is a saved generation/evaluation of the user.")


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
    expires_at: datetime | None = Field(default=None, description="Session expiry (sliding), when logged in.")


class LoginResponse(SessionInfo):
    """Response of ``POST /v1/auth/login``: the session info plus the opaque session token.

    The SvelteKit BFF keeps ``token`` in an httpOnly cookie and sends it to the API as
    ``Authorization: Bearer <token>``; it is never exposed to browser JavaScript.
    """

    token: str


# --- saved data ---------------------------------------------------------------------------------------

SavedName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
"""Name of a saved generation: trimmed first, so a whitespace-only name is rejected (422)."""


class GenerationSave(ContractModel):
    """Save a generation record (``POST /v1/generations``); the record comes from the generation service."""

    name: SavedName
    record_id: str | None = Field(default=None, description="Id of a cached record, if the gateway keeps one.")
    record: GenerationRecord | None = Field(default=None, description="Full record when not cached.")


class GenerationSummary(ContractModel):
    id: str
    name: str
    created_at: datetime
    model: str
    source_item_id: str | None = None


class GenerationRename(ContractModel):
    """Body of ``PATCH /v1/generations/{id}``."""

    name: SavedName


class GenerationListQuery(ContractModel):
    sort: Literal["date", "title"] = "date"
    order: Literal["asc", "desc"] = "desc"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class AdminGenerationSummary(ContractModel):
    """One row of ``GET /v1/admin/generations``: a saved generation, or a rated-but-unsaved one.

    ``source`` tells them apart: ``"saved"`` rows point at a generation of any user (the admin reopens
    the full record via ``GET /v1/admin/generations/{id}``); ``"feedback"`` rows are likes/dislikes that
    were never saved — or whose saved row was deleted — and the ``snapshot`` is all there is of them.
    ``rating`` is the user's own rating, or None when they saved without giving feedback (both thumbs
    stay neutral on the Data page).
    """

    source: Literal["saved", "feedback"]
    id: str = Field(description="Saved generation id, or the feedback row id for unsaved rows.")
    name: str | None = Field(default=None, description="Saved name; null for unsaved feedback rows.")
    created_at: datetime
    model: str | None = None
    source_item_id: str | None = None
    user_id: str
    username: str
    rating: FeedbackRating | None = Field(default=None, description="The user's rating, if they gave one.")
    snapshot: dict[str, Any] | None = Field(
        default=None, description="Feedback snapshot; only set for unsaved ('feedback') rows."
    )


class EvaluationSave(ContractModel):
    """Save an evaluation report (``POST /v1/evaluations``), standalone or linked to a saved generation."""

    report: EvaluationReport
    generation_id: str | None = Field(default=None, description="Saved generation of the same user.")


class SavedEvaluation(ContractModel):
    """A saved evaluation (``GET /v1/evaluations/{id}``); ``report.id`` equals ``id``."""

    id: str
    created_at: datetime
    generation_id: str | None = None
    report: EvaluationReport


class EvaluationSummary(ContractModel):
    id: str
    created_at: datetime
    generation_id: str | None = None
    source_item_id: str | None = None
    reference_item_id: str | None = None
    reference_diagram_id: str | None = None
    has_reference_text: bool = False
    metrics: list[str] = Field(default_factory=list, description="Metric ids in the report.")
    calibration_version: str | None = None


class EvaluationListQuery(ContractModel):
    generation_id: str | None = None
    order: Literal["asc", "desc"] = "desc"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class AdminEvaluationSummary(ContractModel):
    """One row of ``GET /v1/admin/evaluations``: a saved evaluation, or a rated-but-unsaved one.

    Sibling of :class:`AdminGenerationSummary`. ``"saved"`` rows point at an evaluation of any user
    (the admin reopens the full report via ``GET /v1/admin/evaluations/{id}``); ``"feedback"`` rows
    are likes/dislikes that were never saved — or whose saved row was deleted — and the ``snapshot``
    (the full report the client sent) is all there is of them.
    """

    source: Literal["saved", "feedback"]
    id: str = Field(description="Saved evaluation id, or the feedback row id for unsaved rows.")
    created_at: datetime
    generation_id: str | None = None
    source_item_id: str | None = None
    reference_item_id: str | None = None
    reference_diagram_id: str | None = None
    has_reference_text: bool = False
    metrics: list[str] = Field(default_factory=list, description="Metric ids in the report.")
    calibration_version: str | None = None
    user_id: str
    username: str
    rating: FeedbackRating | None = Field(default=None, description="The user's rating, if they gave one.")
    snapshot: dict[str, Any] | None = Field(
        default=None, description="Report snapshot; only set for unsaved ('feedback') rows."
    )


# --- datasets ---------------------------------------------------------------------------------------


class DatasetItemInfo(ContractModel):
    id: str = Field(description="`<dataset>_<item>`")
    name: str
    base_diagram_ids: list[str] = Field(description="Base diagram ids (`v<N>_base`); two for SE II items.")


class DatasetInfo(ContractModel):
    """Response item of ``GET /v1/datasets`` (seeded from ``resources/data``; for the demo picker)."""

    name: str
    items: list[DatasetItemInfo]
