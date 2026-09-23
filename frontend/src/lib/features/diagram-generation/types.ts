export type DatasetItem = {
  value: string;
  label: string;
  group: string;
  specification: string;
  referenceDiagram: string;
};

export type ModelLocation = "remote" | "local";
export type ModelHost =
  | "llamacpp"
  | "openai"
  | "gemini"
  | "mistral"
  | "identity";

export type ModelOption = {
  value: string;
  label: string;
  group: string;
  location: ModelLocation;
  modelHost: ModelHost;
  model: string;
};

export type BackendDatasetItem = {
  id: string;
  group: string;
  name: string;
  specification: string;
  reference_diagram: string;
  diagram_count?: number;
};

export type BackendModel = {
  location: ModelLocation;
  model_host: ModelHost;
  group: string;
  name: string;
  model: string;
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

export type GenerationStep =
  | ThinkingStep
  | OutputStep
  | ToolCallStep
  | ToolResultStep;

export type TokenUsage = {
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  reasoning_tokens?: number;
};

export type GenerationMetadata = {
  stop_reason?: string;
  token_usage?: TokenUsage;
  raw_finish_reason?: string;
};

export type GenerationTrace = {
  steps: GenerationStep[];
  output: string;
  outputBestEffort: boolean;
  outputSource?: string;
  duration?: number;
  metadata?: GenerationMetadata;
};

export type MessagesStreamEvent = {
  type: "messages";
  data: {
    messages: ChatMessage[];
  };
};

export type ThinkingStreamEvent = {
  type: "thinking";
  data: {
    content: string;
    kind?: "intermediate";
    timestamp?: string;
  };
};

export type OutputStreamEvent = {
  type: "output";
  data: {
    content: string;
    kind?: "intermediate" | "result";
    best_effort?: boolean;
    source?: string;
    duration?: number;
    timestamp?: string;
  };
};

export type ToolCallStreamEvent = {
  type: "tool_call";
  data: {
    content: ToolCall;
    kind?: "intermediate";
    timestamp?: string;
  };
};

export type ToolResultStreamEvent = {
  type: "tool_result";
  data: {
    content: ToolResult;
    kind?: "intermediate";
    timestamp?: string;
  };
};

export type MetadataStreamEvent = {
  type: "metadata";
  data: {
    metadata: GenerationMetadata;
  };
};

export type ErrorStreamEvent = {
  type: "error";
  data: {
    error_type?: string;
    message?: string;
    detail?: string;
  };
};

export type DoneStreamEvent = {
  type: "done";
  data?: Record<string, never>;
};

export type GenerationStreamEvent =
  | MessagesStreamEvent
  | ThinkingStreamEvent
  | OutputStreamEvent
  | ToolCallStreamEvent
  | ToolResultStreamEvent
  | MetadataStreamEvent
  | ErrorStreamEvent
  | DoneStreamEvent;

export type GenerationState = {
  messages: ChatMessage[];
  trace: GenerationTrace;
  error: string;
  statusMessage: string;
  done: boolean;
};
