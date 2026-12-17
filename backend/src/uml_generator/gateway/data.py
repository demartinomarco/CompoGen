"""Owner-scoped persistence of generations, evaluations and feedback.

Every function takes the owner's ``user_id``: rows of other users are invisible (reported as not found).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import and_, cast, func, literal, select, union_all
from sqlalchemy.orm import Session

from uml_generator.domains.capabilities import ModelCatalog
from uml_generator.domains.contracts.evaluation import EvaluationReport
from uml_generator.domains.contracts.feedback import (
    AdminEvaluationSummary,
    AdminGenerationSummary,
    DatasetInfo,
    DatasetItemInfo,
    EvaluationListQuery,
    EvaluationSummary,
    Feedback,
    FeedbackCreate,
    FeedbackTargetType,
    GenerationListQuery,
    GenerationSummary,
    SavedEvaluation,
)
from uml_generator.domains.contracts.generation import GenerationRecord
from uml_generator.gateway.models import (
    DatasetItemRow,
    DiagramRow,
    EvaluationRow,
    FeedbackRow,
    GenerationRow,
    JSONType,
    User,
)


class NotFound(Exception):
    pass


def _json(model: Any) -> Any:
    return model.model_dump(mode="json") if model is not None else None


# --- generations ------------------------------------------------------------------------------------


def save_generation(db: Session, user_id: str, name: str, record: GenerationRecord,
                    catalog: ModelCatalog | None = None) -> GenerationRow:
    config = record.config
    snapshot = None
    if catalog is not None:
        entry = catalog.find(config.model.host, config.model.model)
        snapshot = entry.model_dump(mode="json") if entry is not None else None
    row = GenerationRow(
        user_id=user_id,
        name=name.strip(),
        record_id=record.id,
        specification=config.specification,
        source_item_id=config.source_item_id,
        model_host=config.model.host.value,
        model_id=config.model.model,
        model_snapshot=snapshot,
        resolved_config=_json(config),
        adjustments=[_json(a) for a in record.adjustments],
        rendered_prompt=_json(record.rendered_prompt),
        examples=[_json(e) for e in record.examples],
        excluded_item_ids=list(record.excluded_item_ids),
        trace=[_json(step) for step in record.trace],
        diagram=record.diagram,
        raw_output=record.raw_output,
        best_effort=record.best_effort,
        output_rule=record.output_rule,
        stop_reason=record.stop_reason,
        generation_info=record.generation_info,
        timings=_json(record.timings),
        token_usage=_json(record.token_usage),
        code_version=record.code_version,
        template_hashes=dict(record.template_hashes),
        index_version=record.index_version,
        generated_at=record.created_at,
    )
    db.add(row)
    db.flush()
    _adopt_feedback(db, user_id, FeedbackTargetType.GENERATION, record.id, row.id, generation_id=row.id)
    return row


def _adopt_feedback(db: Session, user_id: str, target_type: FeedbackTargetType, old_id: str, new_id: str,
                    *, generation_id: str | None = None, evaluation_id: str | None = None) -> None:
    """Re-point feedback that referenced an unsaved target (``old_id``) at the row just created for it.

    A like given before saving carries the client-side record/report id as ``target_id``; once the target is
    saved under a fresh row id the feedback would otherwise stay orphaned (``linked`` false forever). Adopting
    it here links it to the saved row and refreshes its snapshot from the stored configuration.
    """
    rows = db.scalars(
        select(FeedbackRow).where(
            FeedbackRow.user_id == user_id,
            FeedbackRow.target_type == target_type.value,
            FeedbackRow.target_id == old_id,
            FeedbackRow.generation_id.is_(None),
            FeedbackRow.evaluation_id.is_(None),
        )
    ).all()
    for fb in rows:
        fb.target_id = new_id
        if generation_id is not None:
            fb.generation_id = generation_id
        if evaluation_id is not None:
            fb.evaluation_id = evaluation_id
        target = db.get(GenerationRow, generation_id) if generation_id else (
            db.get(EvaluationRow, evaluation_id) if evaluation_id else None)
        if isinstance(target, GenerationRow):
            fb.snapshot = {"resolved_config": target.resolved_config, "model_snapshot": target.model_snapshot,
                           "diagram": target.diagram, "code_version": target.code_version}
        elif isinstance(target, EvaluationRow):
            fb.snapshot = {"config": target.config, "generation_id": target.generation_id,
                           "calibration_version": target.calibration_version}


def to_record(row: GenerationRow) -> GenerationRecord:
    """Rebuild the ``GenerationRecord``; ``id`` is the saved id and ``created_at`` the generation time."""
    return GenerationRecord.model_validate({
        "id": row.id,
        "created_at": row.generated_at or row.created_at,
        "config": row.resolved_config,
        "adjustments": row.adjustments or [],
        "rendered_prompt": row.rendered_prompt,
        "examples": row.examples or [],
        "excluded_item_ids": row.excluded_item_ids or [],
        "trace": row.trace or [],
        "diagram": row.diagram,
        "raw_output": row.raw_output,
        "best_effort": row.best_effort,
        "output_rule": row.output_rule,
        "stop_reason": row.stop_reason,
        "generation_info": row.generation_info,
        "timings": row.timings or {},
        "token_usage": row.token_usage or {},
        "code_version": row.code_version,
        "template_hashes": row.template_hashes or {},
        "index_version": row.index_version,
    })


def to_summary(row: GenerationRow) -> GenerationSummary:
    return GenerationSummary(id=row.id, name=row.name, created_at=row.created_at, model=row.model_id,
                             source_item_id=row.source_item_id)


def get_generation(db: Session, user_id: str, generation_id: str) -> GenerationRow:
    row = db.get(GenerationRow, generation_id)
    if row is None or row.user_id != user_id:
        raise NotFound(generation_id)
    return row


def list_generations(db: Session, user_id: str, query: GenerationListQuery) -> tuple[list[GenerationRow], int]:
    base = select(GenerationRow).where(GenerationRow.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    key = func.lower(GenerationRow.name) if query.sort == "title" else GenerationRow.created_at
    order = [key.asc() if query.order == "asc" else key.desc(),
             GenerationRow.id.asc() if query.order == "asc" else GenerationRow.id.desc()]
    rows = db.scalars(base.order_by(*order).offset((query.page - 1) * query.page_size)
                      .limit(query.page_size)).all()
    return list(rows), total


def list_admin_generations(db: Session, page: int, page_size: int) -> tuple[list[Any], int]:
    """Everything saved **or rated**, across all users, newest first (admin listing).

    A union of two sources: every user's saved generations (with the owner's rating via LEFT JOIN —
    one row, never two, thanks to the feedback dedup/adoption) plus generation feedback that is not
    linked to any saved row (rated but never saved, or whose saved row was deleted: the FK is
    SET NULL). The snapshot column is only meaningful for the unsaved rows; saved ones reopen
    through ``GET /v1/admin/generations/{id}``.
    """
    saved = (
        select(
            literal("saved").label("source"),
            GenerationRow.id.label("id"),
            GenerationRow.created_at.label("created_at"),
            GenerationRow.name.label("name"),
            GenerationRow.model_id.label("model"),
            GenerationRow.source_item_id.label("source_item_id"),
            GenerationRow.user_id.label("user_id"),
            User.username.label("username"),
            FeedbackRow.rating.label("rating"),
            # Cast so the union column keeps the JSON type: otherwise the NullType member
            # coerces it and SQLite hands the snapshot back as an undecoded string.
            cast(literal(None), JSONType).label("snapshot"),
        )
        .join(User, User.id == GenerationRow.user_id)
        .outerjoin(
            FeedbackRow,
            and_(FeedbackRow.generation_id == GenerationRow.id,
                 FeedbackRow.target_type == FeedbackTargetType.GENERATION.value),
        )
    )
    unsaved = (
        select(
            literal("feedback").label("source"),
            FeedbackRow.id.label("id"),
            FeedbackRow.created_at.label("created_at"),
            literal(None).label("name"),
            literal(None).label("model"),
            literal(None).label("source_item_id"),
            FeedbackRow.user_id.label("user_id"),
            User.username.label("username"),
            FeedbackRow.rating.label("rating"),
            FeedbackRow.snapshot.label("snapshot"),
        )
        .join(User, User.id == FeedbackRow.user_id)
        .where(FeedbackRow.target_type == FeedbackTargetType.GENERATION.value,
               FeedbackRow.generation_id.is_(None))
    )
    sub = union_all(saved, unsaved).subquery()
    total = db.scalar(select(func.count()).select_from(sub)) or 0
    rows = db.execute(
        select(sub).order_by(sub.c.created_at.desc(), sub.c.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), total


def to_admin_generation_summary(row: Any) -> AdminGenerationSummary:
    return AdminGenerationSummary(
        source=row.source, id=row.id, name=row.name, created_at=row.created_at,
        model=row.model, source_item_id=row.source_item_id, user_id=row.user_id,
        username=row.username, rating=row.rating,
        snapshot=row.snapshot if row.source == "feedback" else None,
    )


# --- evaluations ------------------------------------------------------------------------------------


def save_evaluation(db: Session, user_id: str, report: EvaluationReport,
                    generation_id: str | None = None) -> EvaluationRow:
    if generation_id is not None:
        get_generation(db, user_id, generation_id)  # must be the user's own generation
    request = report.request
    reference = request.reference
    row = EvaluationRow(
        user_id=user_id,
        generation_id=generation_id,
        report_id=report.id,
        candidate=request.candidate,
        specification=request.specification,
        source_item_id=request.source_item_id,
        reference_item_id=reference.item_id if reference else None,
        reference_diagram_id=reference.diagram_id if reference else None,
        reference_text=reference.text if reference else None,
        config=_json(request),
        report={"results": [_json(r) for r in report.results]},
        calibration_version=report.calibration_version,
        code_version=report.code_version,
        evaluated_at=report.created_at,
    )
    db.add(row)
    db.flush()
    if report.id:
        _adopt_feedback(db, user_id, FeedbackTargetType.EVALUATION, report.id, row.id, evaluation_id=row.id)
    return row


def to_saved_evaluation(row: EvaluationRow) -> SavedEvaluation:
    report = EvaluationReport.model_validate({
        "id": row.id,
        "created_at": row.evaluated_at or row.created_at,
        "request": row.config,
        "results": (row.report or {}).get("results", []),
        "calibration_version": row.calibration_version,
        "code_version": row.code_version,
    })
    return SavedEvaluation(id=row.id, created_at=row.created_at, generation_id=row.generation_id, report=report)


def to_evaluation_summary(row: EvaluationRow) -> EvaluationSummary:
    return EvaluationSummary(
        id=row.id, created_at=row.created_at, generation_id=row.generation_id,
        source_item_id=row.source_item_id, reference_item_id=row.reference_item_id,
        reference_diagram_id=row.reference_diagram_id, has_reference_text=row.reference_text is not None,
        metrics=[r.get("metric") for r in (row.report or {}).get("results", []) if r.get("metric")],
        calibration_version=row.calibration_version,
    )


def get_evaluation(db: Session, user_id: str, evaluation_id: str) -> EvaluationRow:
    row = db.get(EvaluationRow, evaluation_id)
    if row is None or row.user_id != user_id:
        raise NotFound(evaluation_id)
    return row


def list_evaluations(db: Session, user_id: str, query: EvaluationListQuery) -> tuple[list[EvaluationRow], int]:
    base = select(EvaluationRow).where(EvaluationRow.user_id == user_id)
    if query.generation_id is not None:
        base = base.where(EvaluationRow.generation_id == query.generation_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    key = EvaluationRow.created_at
    order = [key.asc(), EvaluationRow.id.asc()] if query.order == "asc" else [key.desc(), EvaluationRow.id.desc()]
    rows = db.scalars(base.order_by(*order).offset((query.page - 1) * query.page_size)
                      .limit(query.page_size)).all()
    return list(rows), total


def list_admin_evaluations(db: Session, page: int, page_size: int) -> tuple[list[Any], int]:
    """Everything saved **or rated**, across all users, newest first (admin listing).

    Sibling of :func:`list_admin_generations`: the union of every user's saved evaluations (with the
    owner's rating) and evaluation feedback not linked to any saved row. Unsaved evaluation feedback
    carries the full report in its ``snapshot`` (what the client sends for an unsaved target), so
    those rows reopen without an endpoint; saved rows carry their ``report`` for the metric summary
    and reopen through ``GET /v1/admin/evaluations/{id}``.
    """
    saved = (
        select(
            literal("saved").label("source"),
            EvaluationRow.id.label("id"),
            EvaluationRow.created_at.label("created_at"),
            EvaluationRow.generation_id.label("generation_id"),
            EvaluationRow.source_item_id.label("source_item_id"),
            EvaluationRow.reference_item_id.label("reference_item_id"),
            EvaluationRow.reference_diagram_id.label("reference_diagram_id"),
            EvaluationRow.reference_text.isnot(None).label("has_reference_text"),
            EvaluationRow.calibration_version.label("calibration_version"),
            EvaluationRow.report.label("report"),
            cast(literal(None), JSONType).label("snapshot"),
            EvaluationRow.user_id.label("user_id"),
            User.username.label("username"),
            FeedbackRow.rating.label("rating"),
        )
        .join(User, User.id == EvaluationRow.user_id)
        .outerjoin(
            FeedbackRow,
            and_(FeedbackRow.evaluation_id == EvaluationRow.id,
                 FeedbackRow.target_type == FeedbackTargetType.EVALUATION.value),
        )
    )
    unsaved = (
        select(
            literal("feedback").label("source"),
            FeedbackRow.id.label("id"),
            FeedbackRow.created_at.label("created_at"),
            literal(None).label("generation_id"),
            literal(None).label("source_item_id"),
            literal(None).label("reference_item_id"),
            literal(None).label("reference_diagram_id"),
            literal(False).label("has_reference_text"),
            literal(None).label("calibration_version"),
            cast(literal(None), JSONType).label("report"),
            FeedbackRow.snapshot.label("snapshot"),
            FeedbackRow.user_id.label("user_id"),
            User.username.label("username"),
            FeedbackRow.rating.label("rating"),
        )
        .join(User, User.id == FeedbackRow.user_id)
        .where(FeedbackRow.target_type == FeedbackTargetType.EVALUATION.value,
               FeedbackRow.evaluation_id.is_(None))
    )
    sub = union_all(saved, unsaved).subquery()
    total = db.scalar(select(func.count()).select_from(sub)) or 0
    rows = db.execute(
        select(sub).order_by(sub.c.created_at.desc(), sub.c.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), total


def to_admin_evaluation_summary(row: Any) -> AdminEvaluationSummary:
    if row.source == "saved":
        results = (row.report or {}).get("results", [])
        calibration = row.calibration_version
        has_reference_text = bool(row.has_reference_text)
    else:  # unsaved: the client sent the full report as the feedback snapshot
        snap = row.snapshot or {}
        results = snap.get("results") or []
        calibration = snap.get("calibration_version")
        reference = (snap.get("request") or {}).get("reference") or {}
        has_reference_text = reference.get("text") is not None
    return AdminEvaluationSummary(
        source=row.source, id=row.id, created_at=row.created_at,
        generation_id=row.generation_id, source_item_id=row.source_item_id,
        reference_item_id=row.reference_item_id, reference_diagram_id=row.reference_diagram_id,
        has_reference_text=has_reference_text,
        metrics=[r.get("metric") for r in results if r.get("metric")],
        calibration_version=calibration, user_id=row.user_id, username=row.username,
        rating=row.rating, snapshot=row.snapshot if row.source == "feedback" else None,
    )


# --- feedback ---------------------------------------------------------------------------------------


def create_feedback(db: Session, user_id: str, body: FeedbackCreate) -> FeedbackRow:
    """Link the feedback to the user's saved target when it exists, snapshotting its configuration.

    Unsaved targets need a client ``snapshot`` (else ``NotFound``). One row per user and target: sending
    feedback again for the same target updates the existing row (rating, comment, link) instead of adding a
    duplicate — a like that survives a reload must not become a second entry.
    """
    generation_id = evaluation_id = None
    snapshot = body.snapshot
    if body.target_type == FeedbackTargetType.SEARCH:
        pass  # no saved row: the snapshot is the only record
    elif body.target_type == FeedbackTargetType.GENERATION:
        target = db.get(GenerationRow, body.target_id)
        if target is not None and target.user_id == user_id:
            generation_id = target.id
            snapshot = {"resolved_config": target.resolved_config, "model_snapshot": target.model_snapshot,
                        "diagram": target.diagram, "code_version": target.code_version}
    else:
        target = db.get(EvaluationRow, body.target_id)
        if target is not None and target.user_id == user_id:
            evaluation_id = target.id
            snapshot = {"config": target.config, "generation_id": target.generation_id,
                        "calibration_version": target.calibration_version}
    if generation_id is None and evaluation_id is None and snapshot is None:
        raise NotFound(body.target_id)
    existing = db.scalar(
        select(FeedbackRow).where(
            FeedbackRow.user_id == user_id,
            FeedbackRow.target_type == body.target_type.value,
            FeedbackRow.target_id == body.target_id,
        )
    )
    if existing is not None:
        existing.rating = body.rating.value
        existing.comment = body.comment
        existing.snapshot = snapshot
        if generation_id is not None:
            existing.generation_id = generation_id
        if evaluation_id is not None:
            existing.evaluation_id = evaluation_id
        db.flush()
        return existing
    row = FeedbackRow(user_id=user_id, target_type=body.target_type.value, target_id=body.target_id,
                      generation_id=generation_id, evaluation_id=evaluation_id, rating=body.rating.value,
                      comment=body.comment, snapshot=snapshot)
    db.add(row)
    db.flush()
    return row


def delete_feedback(db: Session, user_id: str, target_type: str, target_id: str) -> bool:
    """Remove one of the user's feedback rows — the undo behind re-clicking an active thumb.

    Idempotent by design: a missing row is not an error, so the button that sent it can
    always be clicked again. Returns whether a row was removed.
    """
    row = db.scalar(
        select(FeedbackRow).where(
            FeedbackRow.user_id == user_id,
            FeedbackRow.target_type == target_type,
            FeedbackRow.target_id == target_id,
        )
    )
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def to_feedback(row: FeedbackRow) -> Feedback:
    return Feedback(id=row.id, user_id=row.user_id, created_at=row.created_at, target_type=row.target_type,
                    target_id=row.target_id, rating=row.rating, comment=row.comment, snapshot=row.snapshot,
                    linked=row.generation_id is not None or row.evaluation_id is not None)


def list_feedback(db: Session, user_id: str | None, page: int, page_size: int,
                  target_type: str | None = None) -> tuple[list[FeedbackRow], int]:
    """Feedback of one user, or of everyone when ``user_id`` is None (admin export).

    ``target_type`` optionally narrows the export to one target kind (generation/evaluation/search).
    """
    base = select(FeedbackRow)
    if user_id is not None:
        base = base.where(FeedbackRow.user_id == user_id)
    if target_type is not None:
        base = base.where(FeedbackRow.target_type == target_type)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(FeedbackRow.created_at.desc(), FeedbackRow.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return list(rows), total


# --- datasets ---------------------------------------------------------------------------------------


def list_datasets(db: Session) -> list[DatasetInfo]:
    items = db.scalars(select(DatasetItemRow).order_by(DatasetItemRow.dataset, DatasetItemRow.id)).all()
    bases: dict[str, list[str]] = {}
    for item_id, diagram_id in db.execute(
        select(DiagramRow.item_id, DiagramRow.diagram_id).where(DiagramRow.tag == "base")
        .order_by(DiagramRow.item_id, DiagramRow.version)
    ):
        bases.setdefault(item_id, []).append(diagram_id)
    datasets: dict[str, list[DatasetItemInfo]] = {}
    for item in items:
        datasets.setdefault(item.dataset, []).append(
            DatasetItemInfo(id=item.id, name=item.name, base_diagram_ids=bases.get(item.id, [])))
    return [DatasetInfo(name=name, items=entries) for name, entries in datasets.items()]
