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

export type FinalStep = {
  type: "final";
  content: string;
  timestamp?: string;
  duration?: number;
};

export type AgenticStep = ThinkingStep | ToolCallStep | ToolResultStep | FinalStep;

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

export type AgenticOutput = {
  steps: Exclude<AgenticStep, FinalStep>[];
  finalOutput: string;
  duration?: number;
  metadata?: AgenticMetadata;
};

export type RawAgenticOutput = {
  steps?: AgenticStep[];
  generated?: AgenticStep[];
  finalOutput?: string;
  final_output?: string;
  duration?: number;
  metadata?: AgenticMetadata;
};

export type GenerateDiagramResponse = {
  sent_prompt?: string;
  generated_text?: string;
  agentic_output?: RawAgenticOutput | null;
  messages?: Array<{ role: string; content: string }>;
  generated?: AgenticStep[];
  metadata?: AgenticMetadata;
};
