"""Routes of the gateway (see ``deps`` for the authorization matrix and ``docs/m5_gateway.md``)."""
from __future__ import annotations

import json
from typing import Annotated, Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from uml_generator.domains.capabilities import (
    ModelCapabilities,
    ModelCatalog,
    OverlayUpdateError,
    default_models_path,
    overlay_defaults,
    overlay_entry_capabilities,
    update_overlay_model,
    user_facing,
)
from uml_generator.domains.constraints import CapabilitiesResponse, capabilities_response, validate_or_raise
from uml_generator.domains.contracts.catalog import (
    AdminModelsResponse,
    ModelProbeRequest,
    ModelUpdate,
    ProbeRunStatus,
)
from uml_generator.domains.contracts.common import ErrorDetail
from uml_generator.domains.contracts.evaluation import (
    EvaluationReport,
    EvaluationRequest,
    MetricId,
    MetricResult,
    MetricsCatalog,
)
from uml_generator.domains.contracts.feedback import (
    AdminEvaluationSummary,
    AdminGenerationSummary,
    Credentials,
    DatasetInfo,
    EvaluationListQuery,
    EvaluationSave,
    EvaluationSummary,
    Feedback,
    FeedbackCreate,
    FeedbackTargetType,
    GenerationListQuery,
    GenerationRename,
    GenerationSave,
    GenerationSummary,
    LoginResponse,
    PasswordChange,
    SavedEvaluation,
    SessionInfo,
    UserPublic,
    UserUpdate,
)
from uml_generator.domains.contracts.generation import (
    GenerationRecord,
    GenerationRequest,
    SuggestNameRequest,
    SuggestNameResponse,
)
from uml_generator.domains.contracts.issues import ConstraintViolationResponse
from uml_generator.domains.contracts.search import (
    SEARCH_MODES,
    ItemDetail,
    QueryType,
    SearchPage,
    SearchQuery,
    SearchRequest,
    SearchTarget,
    search_path,
)
from uml_generator.gateway import data, security, users
from uml_generator.gateway.models import AuthSession, DiagramRow, EvaluationRow, GenerationRow, User
from uml_generator.services.api import probe_runs
from uml_generator.services.api.deps import (
    Admin,
    GatewayDep,
    LoggedIn,
    PrincipalDep,
    Saver,
    auth_rate_limited,
    rate_limited,
)
from uml_generator.services.common import get_model_catalog

router = APIRouter()

CatalogDep = Annotated[ModelCatalog, Depends(get_model_catalog)]

_E401 = {401: {"model": ErrorDetail, "description": "Login required."}}
_E403 = {403: {"model": ErrorDetail, "description": "Not authorized (pending user or not an admin)."}}
_E404 = {404: {"model": ErrorDetail, "description": "Not found (or owned by another user)."}}
_E429 = {429: {"model": ErrorDetail, "description": "Rate limit exceeded; see the Retry-After header."}}
_E503 = {503: {"model": ErrorDetail, "description": "Downstream service unavailable (504: timed out)."}}
_SAVER = {**_E401, **_E403}
_PROXY = {**_E429, **_E503}


def _payload(model: Any) -> Any:
    return model.model_dump(mode="json", exclude_unset=True)


def _wants_sse(request: Request) -> bool:
    return "text/event-stream" in request.headers.get("accept", "").lower()


def _uid(principal: Any) -> str:
    return principal.user.id


# --- capabilities and models ------------------------------------------------------------------------


@router.get("/v1/capabilities", response_model=CapabilitiesResponse, tags=["capabilities"],
            summary="Models with capability flags, constraint rules, limits and search modes")
def capabilities(catalog: CatalogDep) -> CapabilitiesResponse:
    # C23: hidden models (OCR/ASR/experimental) are not offered to users; the admin plane
    # (GET /v1/admin/models) and saved configurations keep using the full catalog.
    return capabilities_response(user_facing(catalog))


@router.get("/v1/models", response_model=list[ModelCapabilities], tags=["capabilities"],
            summary="The model catalog (generation and embedding models, visible ones only)")
def models(catalog: CatalogDep,
           role: Annotated[str | None, Query(pattern="^(generation|embedding)$")] = None) -> list[ModelCapabilities]:
    visible = catalog.visible_models()
    if role == "generation":
        return [m for m in visible if m.can_generate]
    if role == "embedding":
        return [m for m in visible if m.embedding]
    return visible


@router.get("/v1/datasets", response_model=list[DatasetInfo], tags=["items"],
            summary="Seeded datasets and their items (for the demo picker)")
def datasets(gateway: GatewayDep) -> list[DatasetInfo]:
    with gateway.session() as db:
        return data.list_datasets(db)


# --- generation (proxied) -----------------------------------------------------------------------------


@router.post(
    "/v1/generate", response_model=GenerationRecord, tags=["generation"],
    responses={422: {"model": ConstraintViolationResponse, "description": "Constraint violation (PLAN §3.5)."},
               **_PROXY},
    summary="Generate a diagram (validated here, then forwarded; SSE pass-through)",
    description="Validated against the §3.5 constraints first (422). With `Accept: text/event-stream` the "
    "generation service's SSE stream is relayed unchanged.",
    dependencies=[Depends(rate_limited("generate"))],
)
async def generate(body: GenerationRequest, request: Request, catalog: CatalogDep, gateway: GatewayDep) -> Any:
    validate_or_raise(body, catalog)
    if _wants_sse(request):
        return await gateway.clients.generation.stream(
            "POST", "/v1/generate", json=_payload(body), headers={"accept": "text/event-stream"})
    return await gateway.clients.generation.forward("POST", "/v1/generate", json=_payload(body))


async def _suggest_name(body: SuggestNameRequest, gateway: GatewayDep) -> Any:
    return await gateway.clients.generation.forward("POST", "/v1/suggest-name", json=_payload(body))


for _path in ("/v1/generations/suggest-name", "/v1/suggest-name"):
    router.post(_path, response_model=SuggestNameResponse, responses=_PROXY, tags=["generations"],
                summary="Suggest a title for a specification (LLM)",
                dependencies=[Depends(rate_limited("suggest-name"))])(_suggest_name)


# --- saved generations ------------------------------------------------------------------------------


@router.get("/v1/generations", response_model=list[GenerationSummary], responses=_SAVER, tags=["generations"],
            summary="The user's saved generations (total count in X-Total-Count)")
def list_generations(query: Annotated[GenerationListQuery, Query()], principal: Saver, gateway: GatewayDep,
                     response: Response) -> list[GenerationSummary]:
    with gateway.session() as db:
        rows, total = data.list_generations(db, _uid(principal), query)
        response.headers["X-Total-Count"] = str(total)
        return [data.to_summary(r) for r in rows]


@router.post("/v1/generations", response_model=GenerationSummary, status_code=201,
             responses={**_SAVER, 422: {"model": ErrorDetail}}, tags=["generations"],
             summary="Save a generation record under a name")
def save_generation(body: GenerationSave, principal: Saver, gateway: GatewayDep,
                    catalog: CatalogDep) -> GenerationSummary:
    if body.record is None:
        raise HTTPException(422, "Send the full `record`: the gateway does not cache generation records.")
    with gateway.session() as db:
        row = data.save_generation(db, _uid(principal), body.name, body.record, catalog)
        return data.to_summary(row)


def _generation_or_404(db: Any, principal: Any, generation_id: str) -> Any:
    try:
        return data.get_generation(db, _uid(principal), generation_id)
    except data.NotFound:
        raise HTTPException(404, "Generation not found.") from None


@router.get("/v1/generations/{generation_id}", response_model=GenerationRecord, responses={**_SAVER, **_E404},
            tags=["generations"])
def get_generation(generation_id: str, principal: Saver, gateway: GatewayDep) -> GenerationRecord:
    with gateway.session() as db:
        return data.to_record(_generation_or_404(db, principal, generation_id))


@router.patch("/v1/generations/{generation_id}", response_model=GenerationSummary,
              responses={**_SAVER, **_E404}, tags=["generations"], summary="Rename a saved generation")
def rename_generation(generation_id: str, body: GenerationRename, principal: Saver,
                      gateway: GatewayDep) -> GenerationSummary:
    with gateway.session() as db:
        row = _generation_or_404(db, principal, generation_id)
        row.name = body.name.strip()
        db.flush()
        return data.to_summary(row)


@router.delete("/v1/generations/{generation_id}", status_code=204, response_class=Response, response_model=None,
               responses={**_SAVER, **_E404}, tags=["generations"])
def delete_generation(generation_id: str, principal: Saver, gateway: GatewayDep) -> None:
    with gateway.session() as db:
        db.delete(_generation_or_404(db, principal, generation_id))


# --- evaluation (proxied) -----------------------------------------------------------------------------


@router.get("/v1/metrics", response_model=MetricsCatalog, responses=_E503, tags=["evaluation"])
async def list_metrics(gateway: GatewayDep) -> Any:
    return await gateway.clients.evaluation.forward("GET", "/v1/metrics")


@router.post("/v1/evaluate", response_model=EvaluationReport, responses=_PROXY, tags=["evaluation"],
             dependencies=[Depends(rate_limited("evaluate"))], summary="Run the evaluation suite")
async def evaluate(body: EvaluationRequest, request: Request, gateway: GatewayDep) -> Any:
    if _wants_sse(request):  # per-metric results as they finish (EvaluationEvent), relayed unchanged
        return await gateway.clients.evaluation.stream(
            "POST", "/v1/evaluate", json=_payload(body), headers={"accept": "text/event-stream"})
    return await gateway.clients.evaluation.forward("POST", "/v1/evaluate", json=_payload(body))


@router.post("/v1/evaluate/{metric}", response_model=MetricResult, responses=_PROXY, tags=["evaluation"],
             dependencies=[Depends(rate_limited("evaluate"))], summary="Run one metric")
async def evaluate_metric(metric: MetricId, body: EvaluationRequest, gateway: GatewayDep) -> Any:
    return await gateway.clients.evaluation.forward("POST", f"/v1/evaluate/{metric.value}", json=_payload(body))


# --- saved evaluations ------------------------------------------------------------------------------


@router.get("/v1/evaluations", response_model=list[EvaluationSummary], responses=_SAVER, tags=["evaluations"],
            summary="The user's saved evaluations (total count in X-Total-Count)")
def list_evaluations(query: Annotated[EvaluationListQuery, Query()], principal: Saver, gateway: GatewayDep,
                     response: Response) -> list[EvaluationSummary]:
    with gateway.session() as db:
        rows, total = data.list_evaluations(db, _uid(principal), query)
        response.headers["X-Total-Count"] = str(total)
        return [data.to_evaluation_summary(r) for r in rows]


@router.post("/v1/evaluations", response_model=SavedEvaluation, status_code=201,
             responses={**_SAVER, **_E404}, tags=["evaluations"],
             summary="Save an evaluation report (standalone or linked to a saved generation)")
def save_evaluation(body: EvaluationSave, principal: Saver, gateway: GatewayDep) -> SavedEvaluation:
    with gateway.session() as db:
        try:
            row = data.save_evaluation(db, _uid(principal), body.report, body.generation_id)
        except data.NotFound:
            raise HTTPException(404, "Generation not found.") from None
        return data.to_saved_evaluation(row)


def _evaluation_or_404(db: Any, principal: Any, evaluation_id: str) -> Any:
    try:
        return data.get_evaluation(db, _uid(principal), evaluation_id)
    except data.NotFound:
        raise HTTPException(404, "Evaluation not found.") from None


@router.get("/v1/evaluations/{evaluation_id}", response_model=SavedEvaluation, responses={**_SAVER, **_E404},
            tags=["evaluations"])
def get_evaluation(evaluation_id: str, principal: Saver, gateway: GatewayDep) -> SavedEvaluation:
    with gateway.session() as db:
        return data.to_saved_evaluation(_evaluation_or_404(db, principal, evaluation_id))


@router.delete("/v1/evaluations/{evaluation_id}", status_code=204, response_class=Response, response_model=None,
               responses={**_SAVER, **_E404}, tags=["evaluations"])
def delete_evaluation(evaluation_id: str, principal: Saver, gateway: GatewayDep) -> None:
    with gateway.session() as db:
        db.delete(_evaluation_or_404(db, principal, evaluation_id))


# --- search (proxied) -------------------------------------------------------------------------------


def _make_search_route(target: SearchTarget, query_type: QueryType) -> Callable[..., Any]:
    path = search_path(target, query_type)

    async def route(body: SearchQuery, gateway: GatewayDep) -> Any:
        try:  # mode check for the combination (same rule as the search service)
            SearchRequest(target=target, query_type=query_type, **body.model_dump())
        except ValidationError as exc:
            raise HTTPException(422, [{"msg": e["msg"], "loc": ["body", "mode"]} for e in exc.errors()]) from None
        return await gateway.clients.search.forward("POST", path, json=_payload(body))

    route.__name__ = f"search_{target.value}_from_{query_type.value}"
    return route


for (_target, _query_type) in SEARCH_MODES:
    router.post(search_path(_target, _query_type), response_model=SearchPage, responses=_PROXY, tags=["search"],
                summary=f"Search {_target.value} from {_query_type.value}",
                dependencies=[Depends(rate_limited("search"))])(_make_search_route(_target, _query_type))


@router.post("/v1/search", response_model=SearchPage, responses=_PROXY, tags=["search"],
             dependencies=[Depends(rate_limited("search"))], summary="Generic search (target in the body)")
async def search(body: SearchRequest, gateway: GatewayDep) -> Any:
    return await gateway.clients.search.forward("POST", "/v1/search", json=_payload(body))


# Dataset item ids (`<dataset>_<item>`): no '/', '?', '#' or dot segments can reach the search service's URL.
_ITEM_ID_PATTERN = r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*$"


@router.get("/v1/items/{item_id}", response_model=ItemDetail, responses={**_E404, **_E503}, tags=["items"],
            summary="Specification and all base diagram alternatives of an item (search service); "
                    "include_variants appends the item's variant diagrams from the gateway database")
async def item_detail(item_id: Annotated[str, Path(pattern=_ITEM_ID_PATTERN, max_length=128)],
                      gateway: GatewayDep,
                      include_variants: bool = False) -> Any:
    upstream = await gateway.clients.search.forward("GET", f"/v1/items/{item_id}")
    if not include_variants or upstream.status_code != 200:
        return upstream
    # The search index holds base diagrams only (hits and alternatives count
    # those); the variants live in the gateway database. Callers that offer
    # them as reference sources (the Evaluate reference picker) ask for them.
    body = json.loads(upstream.body)
    with gateway.session() as db:
        variants = [
            {"diagram_id": row.diagram_id, "content": row.content}
            for row in db.query(DiagramRow)
            .filter(DiagramRow.item_id == item_id, DiagramRow.tag != "base")
            .order_by(DiagramRow.version, DiagramRow.diagram_id)
            .all()
        ]
    body["diagrams"] = [*body.get("diagrams", []), *variants]
    return JSONResponse(body, status_code=200)


# --- feedback ---------------------------------------------------------------------------------------


@router.post("/v1/feedback", response_model=Feedback, status_code=201, responses={**_SAVER, **_E404},
             tags=["feedback"], summary="Thumbs up/down on a generation, evaluation or search hit")
def create_feedback(body: FeedbackCreate, principal: Saver, gateway: GatewayDep) -> Feedback:
    with gateway.session() as db:
        try:
            row = data.create_feedback(db, _uid(principal), body)
        except data.NotFound:
            raise HTTPException(404, "Target not found: save it first or send a `snapshot`.") from None
        return data.to_feedback(row)


@router.get("/v1/feedback", response_model=list[Feedback], responses=_SAVER, tags=["feedback"],
            summary="The user's feedback (total count in X-Total-Count)")
def list_own_feedback(principal: Saver, gateway: GatewayDep, response: Response,
                      page: Annotated[int, Query(ge=1)] = 1,
                      page_size: Annotated[int, Query(ge=1, le=100)] = 20) -> list[Feedback]:
    with gateway.session() as db:
        rows, total = data.list_feedback(db, _uid(principal), page, page_size)
        response.headers["X-Total-Count"] = str(total)
        return [data.to_feedback(r) for r in rows]


@router.delete("/v1/feedback", status_code=204, response_class=Response, response_model=None,
               responses=_SAVER, tags=["feedback"],
               summary="Remove one of the user's feedback rows (undo a like; idempotent)")
def delete_feedback(target_type: Annotated[FeedbackTargetType, Query()],
                    target_id: Annotated[str, Query(min_length=1, max_length=128)],
                    principal: Saver, gateway: GatewayDep) -> None:
    with gateway.session() as db:
        data.delete_feedback(db, _uid(principal), target_type.value, target_id)


# --- auth -------------------------------------------------------------------------------------------


def _session_info(user: User | None, expires_at: Any = None) -> SessionInfo:
    if user is None:
        return SessionInfo(user=None, can_save=False)
    return SessionInfo(user=users.to_public(user), can_save=user.is_authorized, expires_at=expires_at)


@router.post("/v1/auth/login", response_model=LoginResponse, responses={**_E401, **_E429}, tags=["auth"],
             dependencies=[Depends(auth_rate_limited)],
             summary="Log in; returns an opaque session token (pending users get can_save=false)")
def login(body: Credentials, request: Request, gateway: GatewayDep) -> LoginResponse:
    with gateway.session() as db:
        user = users.authenticate(db, body.username, body.password)
        if user is not None:
            token, session = users.create_session(db, user, ttl=gateway.session_ttl,
                                                  secret=gateway.settings.session_secret,
                                                  user_agent=request.headers.get("user-agent"))
            info = _session_info(user, session.expires_at)
    if user is None:
        raise HTTPException(401, "Invalid username or password.")
    return LoginResponse(**info.model_dump(), token=token)


@router.post("/v1/auth/register", response_model=UserPublic, status_code=201,
             responses={403: {"model": ErrorDetail}, 409: {"model": ErrorDetail}, **_E429}, tags=["auth"],
             dependencies=[Depends(auth_rate_limited)],
             summary="Self-registration: the account waits for an admin's authorization")
def register(body: Credentials, gateway: GatewayDep) -> UserPublic:
    if not gateway.settings.allow_registration:
        raise HTTPException(403, "Registration is disabled.")
    with gateway.session() as db:
        return users.to_public(users.create_user(db, body.username, body.password))


@router.post("/v1/auth/logout", status_code=204, response_class=Response, response_model=None, tags=["auth"],
             summary="End the current session (no-op without one)")
def logout(principal: PrincipalDep, gateway: GatewayDep) -> None:
    if principal.session_id is None:
        return
    with gateway.session() as db:
        session = db.get(AuthSession, principal.session_id)
        if session is not None:
            db.delete(session)


@router.get("/v1/auth/me", response_model=SessionInfo, tags=["auth"],
            summary="Who is calling (user None when anonymous or the token is invalid/expired)")
def me(principal: PrincipalDep, request: Request) -> SessionInfo:
    return _session_info(principal.user, getattr(request.state, "session_expires_at", None))


@router.post("/v1/auth/password", status_code=204, response_class=Response, response_model=None,
             responses={**_E401, 403: {"model": ErrorDetail}}, tags=["auth"],
             summary="Change the own password (ends the user's other sessions)")
def change_own_password(body: PasswordChange, principal: LoggedIn, gateway: GatewayDep) -> None:
    with gateway.session() as db:
        user = db.get(User, _uid(principal))
        if user is None:
            raise HTTPException(401, "Login required.")
        if not body.current_password or not security.verify_password(user.password_hash,
                                                                              body.current_password):
            raise HTTPException(403, "The current password is wrong.")
        users.set_password(db, user, body.new_password, keep_session_id=principal.session_id)


# --- admin ------------------------------------------------------------------------------------------

_ADMIN = {**_E401, **_E403}


def _user_or_404(db: Any, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found.")
    return user


@router.get("/v1/admin/users", response_model=list[UserPublic], responses=_ADMIN, tags=["admin"],
            summary="All users (pending first, then by username)")
def list_users(_principal: Admin, gateway: GatewayDep) -> list[UserPublic]:
    from sqlalchemy import select

    with gateway.session() as db:
        rows = db.scalars(select(User).order_by(User.is_authorized, User.username)).all()
        return [users.to_public(u) for u in rows]


@router.patch("/v1/admin/users/{user_id}", response_model=UserPublic,
              responses={**_ADMIN, **_E404, 409: {"model": ErrorDetail}}, tags=["admin"],
              summary="Authorize/revoke, make/unmake admin (no self-lockout, never zero admins)")
def update_user(user_id: str, body: UserUpdate, principal: Admin, gateway: GatewayDep) -> UserPublic:
    with gateway.session() as db:
        actor = _user_or_404(db, _uid(principal))
        target = _user_or_404(db, user_id)
        return users.to_public(users.update_user(db, actor, target, is_authorized=body.is_authorized,
                                                 is_admin=body.is_admin))


@router.post("/v1/admin/users/{user_id}/password", status_code=204, response_class=Response,
             response_model=None, responses={**_ADMIN, **_E404}, tags=["admin"],
             summary="Reset a user's password (`current_password` is ignored; ends their sessions)")
def reset_password(user_id: str, body: PasswordChange, principal: Admin, gateway: GatewayDep) -> None:
    with gateway.session() as db:
        target = _user_or_404(db, user_id)
        keep = principal.session_id if target.id == _uid(principal) else None
        users.set_password(db, target, body.new_password, keep_session_id=keep)


@router.delete("/v1/admin/users/{user_id}", status_code=204, response_class=Response, response_model=None,
               responses={**_ADMIN, **_E404, 409: {"model": ErrorDetail}}, tags=["admin"],
               summary="Delete a user and their data (not yourself, not the last admin)")
def delete_user(user_id: str, principal: Admin, gateway: GatewayDep) -> None:
    with gateway.session() as db:
        actor = _user_or_404(db, _uid(principal))
        users.delete_user(db, actor, _user_or_404(db, user_id))


@router.get("/v1/admin/feedback", response_model=list[Feedback], responses=_ADMIN, tags=["admin"],
            summary="All feedback (research export; optional target_type filter; total count in X-Total-Count)")
def list_all_feedback(_principal: Admin, gateway: GatewayDep, response: Response,
                      page: Annotated[int, Query(ge=1)] = 1,
                      page_size: Annotated[int, Query(ge=1, le=500)] = 100,
                      target_type: Annotated[FeedbackTargetType | None, Query()] = None) -> list[Feedback]:
    with gateway.session() as db:
        rows, total = data.list_feedback(db, None, page, page_size, target_type=target_type)
        response.headers["X-Total-Count"] = str(total)
        return [data.to_feedback(r) for r in rows]


@router.get("/v1/admin/generations", response_model=list[AdminGenerationSummary], responses=_ADMIN,
            tags=["admin"],
            summary="All users' saved generations plus rated-but-unsaved ones (newest first; "
                    "total count in X-Total-Count)")
def list_admin_generations(_principal: Admin, gateway: GatewayDep, response: Response,
                           page: Annotated[int, Query(ge=1)] = 1,
                           page_size: Annotated[int, Query(ge=1, le=100)] = 20) -> list[AdminGenerationSummary]:
    with gateway.session() as db:
        rows, total = data.list_admin_generations(db, page, page_size)
        response.headers["X-Total-Count"] = str(total)
        return [data.to_admin_generation_summary(r) for r in rows]


@router.get("/v1/admin/generations/{generation_id}", response_model=GenerationRecord,
            responses={**_ADMIN, **_E404}, tags=["admin"],
            summary="Any user's saved generation, in full (admin review)")
def get_admin_generation(generation_id: str, _principal: Admin, gateway: GatewayDep) -> GenerationRecord:
    with gateway.session() as db:
        row = db.get(GenerationRow, generation_id)
        if row is None:
            raise HTTPException(404, "Generation not found.")
        return data.to_record(row)


@router.get("/v1/admin/evaluations", response_model=list[AdminEvaluationSummary], responses=_ADMIN,
            tags=["admin"],
            summary="All users' saved evaluations plus rated-but-unsaved ones (newest first; "
                    "total count in X-Total-Count)")
def list_admin_evaluations(_principal: Admin, gateway: GatewayDep, response: Response,
                           page: Annotated[int, Query(ge=1)] = 1,
                           page_size: Annotated[int, Query(ge=1, le=100)] = 20) -> list[AdminEvaluationSummary]:
    with gateway.session() as db:
        rows, total = data.list_admin_evaluations(db, page, page_size)
        response.headers["X-Total-Count"] = str(total)
        return [data.to_admin_evaluation_summary(r) for r in rows]


@router.get("/v1/admin/evaluations/{evaluation_id}", response_model=SavedEvaluation,
            responses={**_ADMIN, **_E404}, tags=["admin"],
            summary="Any user's saved evaluation, in full (admin review)")
def get_admin_evaluation(evaluation_id: str, _principal: Admin, gateway: GatewayDep) -> SavedEvaluation:
    with gateway.session() as db:
        row = db.get(EvaluationRow, evaluation_id)
        if row is None:
            raise HTTPException(404, "Evaluation not found.")
        return data.to_saved_evaluation(row)


# --- admin: model catalog (C23/C24 — visibility, display names, capabilities, capability check) -------
# The probe routes are registered before any parameterized /v1/admin/models/{model_id} route so that
# "probe" is never captured as a model id.

@router.get("/v1/admin/models", response_model=AdminModelsResponse, responses=_ADMIN, tags=["admin"],
            summary="The full model catalog (hidden models included) with the catalog status and the "
                    "last capability-check run")
def admin_models(_principal: Admin, catalog: CatalogDep) -> AdminModelsResponse:
    return AdminModelsResponse(models=catalog.models, status=catalog.status, probe=probe_runs.status())


@router.post("/v1/admin/models/probe", response_model=ProbeRunStatus, status_code=202,
             responses={**_ADMIN, 409: {"model": ErrorDetail, "description": "A run is already active."}},
             tags=["admin"],
             summary="Start the automatic capability check for the active (visible) models; one run at a time")
def start_model_probe(body: ModelProbeRequest | None, _principal: Admin) -> ProbeRunStatus:
    request = body or ModelProbeRequest()
    status = probe_runs.start(all_active=request.all, models=request.models)
    if status is None:
        raise HTTPException(409, "A capability check is already running.")
    return status


@router.get("/v1/admin/models/probe", response_model=ProbeRunStatus, responses=_ADMIN, tags=["admin"],
            summary="The capability-check run started from the admin UI (404 when none ran in this process)")
def model_probe_status(_principal: Admin) -> ProbeRunStatus:
    status = probe_runs.status()
    if status is None:
        raise HTTPException(404, "No capability check has run in this process.")
    return status


@router.patch("/v1/admin/models/{model_id}", response_model=ModelCapabilities,
              responses={**_ADMIN, **_E404,
                         409: {"model": ErrorDetail, "description": "A capability check is running."},
                         422: {"model": ErrorDetail, "description": "The update is invalid."}},
              tags=["admin"],
              summary="Adjust one catalog model (visibility, display name, group, capabilities, context "
                      "size, notes); written to models.json. Hidden models stay resolvable for saved configs.")
def update_model(model_id: str, body: ModelUpdate, _principal: Admin, catalog: CatalogDep) -> ModelCapabilities:
    current = next((m for m in catalog.models if m.model == model_id), None)
    if current is None:
        raise HTTPException(404, f"Model {model_id!r} is not in the catalog.")
    if probe_runs.is_running():
        raise HTTPException(409, "A capability check is running and rewrites the catalog file; "
                                 "wait for it to finish before editing models.")
    updates = body.model_dump(mode="json", exclude_unset=True)
    try:
        entry = update_overlay_model(
            default_models_path(), model_id, updates, defaults=overlay_defaults(current),
        )
    except OverlayUpdateError as exc:
        raise HTTPException(422, str(exc)) from exc
    # The catalog cache refreshes on the next read (the file's mtime changed); report the resolved
    # model now, carrying the availability the running endpoint gave it.
    return overlay_entry_capabilities(entry, available=current.available)
