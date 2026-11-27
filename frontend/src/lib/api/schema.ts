/**
 * Short aliases for the gateway schemas generated in `types.ts` (`npm run gen:api-types`), plus the
 * few shapes the frontend needs that the contract does not define yet (see `docs/api-gaps.md`).
 */
import type { components } from "./types";

type S = components["schemas"];

export type CapabilitiesResponse = S["CapabilitiesResponse"];
export type ModelCapabilities = S["ModelCapabilities"];
export type ConstraintRule = S["ConstraintRule"];
export type Limits = S["Limits"];
export type SearchModesRule = S["SearchModesRule"];
export type Adjustment = S["Adjustment"];
export type Violation = S["Violation"];
export type ConstraintViolationResponse = S["ConstraintViolationResponse"];

export type GenerationRequest = S["GenerationRequest"];
export type GenerationRecord = S["GenerationRecord"];
export type GenerationSave = S["GenerationSave"];
export type GenerationSummary = S["GenerationSummary"];
export type PromptingConfig = S["PromptingConfig"];
export type AgenticSettings = S["AgenticSettings"];
export type DecodingConfig = S["DecodingConfig"];
export type ModelRef = S["ModelRef"];
export type ModelHost = S["ModelHost"];
export type PromptFormat = S["PromptFormat"];
export type RagMode = S["RagMode"];
export type ExampleUsed = S["ExampleUsed"];
export type ThinkingStep = S["ThinkingStep"];
export type ToolCallStep = S["ToolCallStep"];
export type ToolResultStep = S["ToolResultStep"];
export type OutputStep = S["OutputStep"];
export type TokenUsageInfo = S["TokenUsageInfo"];
export type SuggestNameResponse = S["SuggestNameResponse"];

export type MetricsCatalog = S["MetricsCatalog"];
export type MetricInfo = S["MetricInfo"];
export type MetricId = S["MetricId"];
export type MetricResult = S["MetricResult"];
export type MetricFamily = S["MetricFamily"];
export type MetricMode = S["MetricMode"];
export type HeuristicValue = S["HeuristicValue"];
export type EvaluationRequest = S["EvaluationRequest"];
export type EvaluationReport = S["EvaluationReport"];
export type ReferenceInput = S["ReferenceInput"];

export type SearchRequest = S["SearchRequest"];
export type SearchQuery = S["SearchQuery"];
export type SearchPage = S["SearchPage"];
export type SearchHit = S["SearchHit"];
export type SearchTarget = S["SearchTarget"];
export type SearchMode = S["SearchMode"];
export type QueryType = S["QueryType"];
export type ItemDetail = S["ItemDetail"];
export type ItemDiagram = S["ItemDiagram"];

export type FeedbackCreate = S["FeedbackCreate"];
export type Feedback = S["Feedback"];
export type FeedbackRating = S["FeedbackRating"];

export type Credentials = S["Credentials"];
export type SessionInfo = S["SessionInfo"];
export type UserPublic = S["UserPublic"];
export type UserUpdate = S["UserUpdate"];
export type PasswordChange = S["PasswordChange"];

/** A step of the generation trace (`GenerationRecord.trace` is untyped in the contract). */
export type TraceStep =
  | ThinkingStep
  | ToolCallStep
  | ToolResultStep
  | OutputStep;

/**
 * NOT IN THE CONTRACT (gap G1): `GET /v1/items?dataset=` listing dataset items for the demo picker.
 * Assumed shape; see `docs/api-gaps.md`.
 */
export type ItemSummary = {
  item_id: string;
  dataset: string;
  title: string;
  diagram_ids: string[];
};

/** NOT IN THE CONTRACT (gap G1): `GET /v1/datasets`. */
export type DatasetInfo = {
  id: string;
  title: string;
  item_count: number;
};

export const ANONYMOUS_SESSION: SessionInfo = { user: null, can_save: false };
