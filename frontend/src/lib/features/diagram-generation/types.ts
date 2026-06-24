export type DatasetItem = {
  value: string;
  label: string;
  group: string;
  specification: string;
  referenceDiagram: string;
};

export type ModelOption = {
  value: string;
  label: string;
  group: string;
  modelPath?: string;
};

export type ChatMessage = {
  role: "system" | "user" | "assistant";
  content: string;
};

export type ToolCall = {
  id: string;
  name: string;
  parameters: Record<string, unknown>;
};

export type ToolResult = {
  callId?: string;
  call_id?: string;
  name: string;
  success: boolean;
  response: unknown;
};

export type ThinkingStep = {
  type: "thinking";
  content: string;
  timestamp: string;
};

export type OutputStep = {
  type: "output";
  content: string;
  timestamp: string;
};

export type ToolCallStep = {
  type: "tool_call";
  content: ToolCall;
  timestamp: string;
};

export type ToolResultStep = {
  type: "tool_result";
  content: ToolResult;
  timestamp: string;
};

export type AgenticStep =
  | ThinkingStep
  | OutputStep
  | ToolCallStep
  | ToolResultStep;

/**
 * Temporary compatibility only.
 * The new Python model should emit `type: "output"` instead of `type: "final"`.
 */
export type LegacyFinalStep = {
  type: "final";
  content: string;
  timestamp?: string;
  duration?: number;
};

export type GeneratedStep = AgenticStep | LegacyFinalStep;

export type TokenUsage = {
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  reasoning_tokens?: number;
};

export type AgenticMetadata = {
  stop_reason?: string;
  token_usage?: TokenUsage;
  raw_finish_reason?: string;
};

export type AgenticTrace = {
  steps: AgenticStep[];
  output: string;
  duration?: number;
  metadata?: AgenticMetadata;
};

export type GenerateDiagramResponse = {
  messages?: ChatMessage[];
  generated?: GeneratedStep[];
  metadata?: AgenticMetadata;
};
