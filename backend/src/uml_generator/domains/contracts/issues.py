"""Constraint issues and rule descriptions (PLAN §3.5).

The logic lives in ``domains.constraints``; these models are here so that records and API responses can
reference them without importing the resolver.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import Field

from uml_generator.domains.contracts.common import ContractModel


class RuleKind(str, Enum):
    COERCION = "coercion"
    """The request is auto-fixed and the change is reported as an ``Adjustment``."""
    VIOLATION = "violation"
    """The request is rejected with 422 and the problem is reported as a ``Violation``."""
    SCHEMA = "schema"
    """Enforced by the pydantic schema itself (range checks); also rejected with 422."""


class Adjustment(ContractModel):
    kind: Literal["adjustment"] = "adjustment"
    rule: str
    field: str = Field(description="Dotted path in GenerationRequest, e.g. `prompting.few_shot.enabled`.")
    old: Any = None
    new: Any = None
    message: str


class Violation(ContractModel):
    kind: Literal["violation"] = "violation"
    rule: str
    field: str
    message: str


class ConstraintRule(ContractModel):
    """Serializable description of a rule, served by ``GET /v1/capabilities``."""

    id: str
    kind: RuleKind
    fields: list[str] = Field(description="Request fields the rule constrains (dotted paths).")
    requires: list[str] = Field(
        default_factory=list,
        description="Model capability flags (or `model_host=llamacpp`) the rule depends on.",
    )
    description: str


class ConstraintViolationResponse(ContractModel):
    """422 body returned when a GenerationRequest violates the constraints."""

    detail: str = "Invalid generation configuration."
    violations: list[Violation]
    adjustments: list[Adjustment] = Field(default_factory=list)
