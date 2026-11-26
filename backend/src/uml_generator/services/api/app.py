"""Gateway / core API (PLAN §3.1, M5): auth, persistence, rate limits, constraint validation and
routing to the generation, evaluation and search services.

Implemented now: ``GET /health`` and ``GET /v1/capabilities`` (catalog + constraint rules). Everything
else is a typed placeholder returning 501.

Run: ``uvicorn uml_generator.services.api.app:app``.
"""
from __future__ import annotations

from typing import Annotated, Any, Callable

from fastapi import Depends, Query, Response

from uml_generator.domains.capabilities import ModelCatalog
from uml_generator.domains.constraints import (
    CapabilitiesResponse,
    capabilities_response,
    validate_or_raise,
)
from uml_generator.domains.contracts.evaluation import (
    EvaluationReport,
    EvaluationRequest,
    MetricId,
    MetricResult,
    MetricsCatalog,
)
from uml_generator.domains.contracts.feedback import (
    Credentials,
    Feedback,
    FeedbackCreate,
    GenerationListQuery,
    GenerationSave,
    GenerationSummary,
    PasswordChange,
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
from uml_generator.services.common import (
    NOT_IMPLEMENTED,
    create_service_app,
    get_model_catalog,
    not_implemented,
)

app = create_service_app(
    "api",
    title="CompoGen API gateway",
    description="Auth, users, saved generations/evaluations, feedback, capabilities, and routing to the "
    "generation, evaluation and search services.",
)

_PH = NOT_IMPLEMENTED
_GENERATE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **NOT_IMPLEMENTED,
    422: {"model": ConstraintViolationResponse, "description": "Constraint violation (PLAN §3.5)."},
}


# --- capabilities (real) ---------------------------------------------------------------------------


@app.get(
    "/v1/capabilities",
    response_model=CapabilitiesResponse,
    tags=["capabilities"],
    summary="Models with capability flags, constraint rules, limits and search modes",
)
def capabilities(catalog: ModelCatalog = Depends(get_model_catalog)) -> CapabilitiesResponse:
    return capabilities_response(catalog)


# --- generation --------------------------------------------------------------------------------------


@app.post("/v1/generate", response_model=GenerationRecord, responses=_GENERATE_RESPONSES, tags=["generation"],
          summary="Generate a diagram (SSE pass-through to the generation service)")
def generate(body: GenerationRequest, catalog: ModelCatalog = Depends(get_model_catalog)) -> GenerationRecord:
    validate_or_raise(body, catalog)
    not_implemented("M5")


@app.post("/v1/generations/suggest-name", response_model=SuggestNameResponse, responses=_PH,
          tags=["generations"])
def suggest_name(body: SuggestNameRequest) -> SuggestNameResponse:
    not_implemented("M5")


@app.get("/v1/generations", response_model=list[GenerationSummary], responses=_PH, tags=["generations"])
def list_generations(query: Annotated[GenerationListQuery, Query()]) -> list[GenerationSummary]:
    not_implemented("M5")


@app.post("/v1/generations", response_model=GenerationSummary, status_code=201, responses=_PH,
          tags=["generations"])
def save_generation(body: GenerationSave) -> GenerationSummary:
    not_implemented("M5")


@app.get("/v1/generations/{generation_id}", response_model=GenerationRecord, responses=_PH,
         tags=["generations"])
def get_generation(generation_id: str) -> GenerationRecord:
    not_implemented("M5")


@app.delete("/v1/generations/{generation_id}", status_code=204, response_class=Response, response_model=None, responses=_PH,
            tags=["generations"])
def delete_generation(generation_id: str) -> None:
    not_implemented("M5")


# --- evaluation --------------------------------------------------------------------------------------


@app.get("/v1/metrics", response_model=MetricsCatalog, responses=_PH, tags=["evaluation"])
def list_metrics() -> MetricsCatalog:
    not_implemented("M5")


@app.post("/v1/evaluate", response_model=EvaluationReport, responses=_PH, tags=["evaluation"])
def evaluate(body: EvaluationRequest) -> EvaluationReport:
    not_implemented("M5")


@app.post("/v1/evaluate/{metric}", response_model=MetricResult, responses=_PH, tags=["evaluation"])
def evaluate_metric(metric: MetricId, body: EvaluationRequest) -> MetricResult:
    not_implemented("M5")


@app.get("/v1/evaluations", response_model=list[EvaluationReport], responses=_PH, tags=["evaluations"])
def list_evaluations() -> list[EvaluationReport]:
    not_implemented("M5")


@app.post("/v1/evaluations", response_model=EvaluationReport, status_code=201, responses=_PH,
          tags=["evaluations"])
def save_evaluation(body: EvaluationReport) -> EvaluationReport:
    not_implemented("M5")


@app.get("/v1/evaluations/{evaluation_id}", response_model=EvaluationReport, responses=_PH,
         tags=["evaluations"])
def get_evaluation(evaluation_id: str) -> EvaluationReport:
    not_implemented("M5")


# --- search ------------------------------------------------------------------------------------------


def _make_search_route(target: SearchTarget, query_type: QueryType) -> Callable[[SearchQuery], SearchPage]:
    def route(body: SearchQuery) -> SearchPage:
        not_implemented("M5")

    route.__name__ = f"search_{target.value}_from_{query_type.value}"
    return route


for (_target, _query_type) in SEARCH_MODES:
    app.post(search_path(_target, _query_type), response_model=SearchPage, responses=_PH, tags=["search"],
             summary=f"Search {_target.value} from {_query_type.value}")(
        _make_search_route(_target, _query_type)
    )


@app.post("/v1/search", response_model=SearchPage, responses=_PH, tags=["search"])
def search(body: SearchRequest) -> SearchPage:
    not_implemented("M5")


@app.get("/v1/items/{item_id}", response_model=ItemDetail, responses=_PH, tags=["items"])
def item_detail(item_id: str) -> ItemDetail:
    not_implemented("M5")


# --- feedback ----------------------------------------------------------------------------------------


@app.post("/v1/feedback", response_model=Feedback, status_code=201, responses=_PH, tags=["feedback"])
def create_feedback(body: FeedbackCreate) -> Feedback:
    not_implemented("M5")


# --- auth and users ----------------------------------------------------------------------------------


@app.post("/v1/auth/login", response_model=SessionInfo, responses=_PH, tags=["auth"])
def login(body: Credentials) -> SessionInfo:
    not_implemented("M5")


@app.post("/v1/auth/register", response_model=UserPublic, status_code=201, responses=_PH, tags=["auth"])
def register(body: Credentials) -> UserPublic:
    not_implemented("M5")


@app.post("/v1/auth/logout", status_code=204, response_class=Response, response_model=None, responses=_PH, tags=["auth"])
def logout() -> None:
    not_implemented("M5")


@app.get("/v1/auth/me", response_model=SessionInfo, responses=_PH, tags=["auth"])
def me() -> SessionInfo:
    not_implemented("M5")


@app.post("/v1/auth/password", status_code=204, response_class=Response, response_model=None, responses=_PH, tags=["auth"])
def change_own_password(body: PasswordChange) -> None:
    not_implemented("M5")


@app.get("/v1/admin/users", response_model=list[UserPublic], responses=_PH, tags=["admin"])
def list_users() -> list[UserPublic]:
    not_implemented("M5")


@app.patch("/v1/admin/users/{user_id}", response_model=UserPublic, responses=_PH, tags=["admin"])
def update_user(user_id: str, body: UserUpdate) -> UserPublic:
    not_implemented("M5")


@app.post("/v1/admin/users/{user_id}/password", status_code=204, response_class=Response, response_model=None, responses=_PH,
          tags=["admin"])
def reset_password(user_id: str, body: PasswordChange) -> None:
    not_implemented("M5")


@app.delete("/v1/admin/users/{user_id}", status_code=204, response_class=Response, response_model=None, responses=_PH,
            tags=["admin"])
def delete_user(user_id: str) -> None:
    not_implemented("M5")
