"""Shared pydantic contracts for the CompoGen services (PLAN §1.3, M0.4).

Submodules: ``common``, ``generation``, ``evaluation``, ``search``, ``feedback`` (gateway DTOs) and
``issues`` (constraint adjustments/violations). Capabilities and the constraint resolver live in
``uml_generator.domains.capabilities`` and ``uml_generator.domains.constraints``.

``catalog`` (the admin model management DTOs) is deliberately *not* re-exported here: it imports
``domains.capabilities``, which itself imports ``contracts.common``/``contracts.evaluation`` — an
eager re-export would make every ``contracts`` import circular. Import it directly
(``from uml_generator.domains.contracts.catalog import ...``).
"""
from uml_generator.domains.contracts.common import (
    CalibrationBackend,
    CalibrationStatus,
    ContractModel,
    ErrorDetail,
    ModelLocation,
    ServiceHealth,
)
from uml_generator.domains.contracts.evaluation import (
    CALIBRATIONS,
    DEFAULT_HEURISTICS,
    METRICS,
    CalibrationInfo,
    EvaluationReport,
    EvaluationRequest,
    HeuristicValue,
    MetricFamily,
    MetricId,
    MetricInfo,
    MetricMode,
    MetricResult,
    MetricsCatalog,
    MetricStatus,
    ReferenceInput,
    calibration_status,
    default_suite,
    metrics_catalog,
)
from uml_generator.domains.contracts.feedback import (
    Credentials,
    Feedback,
    FeedbackCreate,
    FeedbackRating,
    FeedbackTargetType,
    GenerationListQuery,
    GenerationSave,
    GenerationSummary,
    PasswordChange,
    SessionInfo,
    UserPublic,
    UserUpdate,
)
from uml_generator.domains.contracts.generation import (
    AgenticSettings,
    CotConfig,
    DecodingConfig,
    ExampleSelector,
    ExampleUsed,
    FewShotConfig,
    FewShotSelection,
    GenerationRecord,
    GenerationRequest,
    ModelRef,
    OutputStep,
    PromptingConfig,
    RagConfig,
    RagMode,
    RagTarget,
    RenderedPrompt,
    SuggestNameRequest,
    SuggestNameResponse,
    ThinkingStep,
    Timings,
    TokenUsageInfo,
    ToolCallStep,
    ToolResultStep,
    TraceStep,
)
from uml_generator.domains.contracts.issues import (
    Adjustment,
    ConstraintRule,
    ConstraintViolationResponse,
    RuleKind,
    Violation,
)
from uml_generator.domains.contracts.search import (
    SEARCH_MODES,
    QueryType,
    ItemDetail,
    ItemDiagram,
    SearchHit,
    SearchHitKind,
    SearchMode,
    SearchPage,
    SearchQuery,
    SearchRequest,
    SearchTarget,
    allowed_modes,
    default_mode,
    search_path,
)
