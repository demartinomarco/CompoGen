/**
 * Represents an item in the dataset used for diagram generation,
 * typically mapped to a UI selection list.
 */
export type DatasetItem = {
  value: string;
  label: string;
  group: string;
  specification: string;
  referenceDiagram: string;
};

/**
 * Specifies whether the model is hosted on a remote server or locally.
 */
export type ModelLocation = "remote" | "local";

/**
 * Supported model hosts/providers for diagram generation.
 */
export type ModelHost =
  | "llamacpp"
  | "openai"
  | "gemini"
  | "mistral"
  | "identity";

/**
 * Configuration option for a model, used in the model selection UI.
 */
export type ModelOption = {
  value: string;
  label: string;
  group: string;
  location: ModelLocation;
  modelHost: ModelHost;
  model: string;
};

/**
 * Dataset item as returned by the backend API.
 */
export type BackendDatasetItem = {
  id: string;
  group: string;
  name: string;
  specification: string;
  reference_diagram: string;
  diagram_count?: number;
};

/**
 * Model definition as returned by the backend API.
 */
export type BackendModel = {
  location: ModelLocation;
  model_host: ModelHost;
  group: string;
  name: string;
  model: string;
};

/**
 * A single message in a chat conversation.
 */
export type ChatMessage = {
  role: "system" | "user" | "assistant";
  content: string;
};

/**
 * A tool call requested by the LLM.
 */
export type ToolCall = {
  id: string;
  name: string;
  parameters: Record<string, unknown>;
};

/**
 * The result of a tool execution.
 */
export type ToolResult = {
  callId?: string;
  call_id?: string;
  name: string;
  success: boolean;
  response: unknown;
};

/**
 * A step in the generation process where the model is "thinking".
 */
export type ThinkingStep = {
  type: "thinking";
  content: string;
  timestamp: string;
};

/**
 * A step in the generation process where the model produces output.
 */
export type OutputStep = {
  type: "output";
  content: string;
  timestamp: string;
};

/**
 * A step in the generation process where a tool is called.
 */
export type ToolCallStep = {
  type: "tool_call";
  content: ToolCall;
  timestamp: string;
};

/**
 * A step in the generation process where a tool result is received.
 */
export type ToolResultStep = {
  type: "tool_result";
  content: ToolResult;
  timestamp: string;
};

/**
 * A union of all possible steps in a generation trace.
 */
export type GenerationStep =
  | ThinkingStep
  | OutputStep
  | ToolCallStep
  | ToolResultStep;

/**
 * Token usage statistics for a generation request.
 */
export type TokenUsage = {
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  reasoning_tokens?: number;
};

/**
 * Metadata associated with the completion of a generation.
 */
export type GenerationMetadata = {
  stop_reason?: string;
  token_usage?: TokenUsage;
  raw_finish_reason?: string;
};

/**
 * A full trace of the generation process, including steps and final output.
 */
export type GenerationTrace = {
  steps: GenerationStep[];
  output: string;
  outputBestEffort: boolean;
  outputSource?: string;
  duration?: number;
  metadata?: GenerationMetadata;
};

/**
 * Event emitted when messages are streamed.
 */
export type MessagesStreamEvent = {
  type: "messages";
  data: {
    messages: ChatMessage[];
  };
};

/**
 * Event emitted when thinking content is streamed.
 */
export type ThinkingStreamEvent = {
  type: "thinking";
  data: {
    content: string;
    kind?: "intermediate";
    timestamp?: string;
  };
};

/**
 * Event emitted when output content is streamed.
 */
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

/**
 * Event emitted when a tool call is streamed.
 */
export type ToolCallStreamEvent = {
  type: "tool_call";
  data: {
    content: ToolCall;
    kind?: "intermediate";
    timestamp?: string;
  };
};

/**
 * Event emitted when a tool result is streamed.
 */
export type ToolResultStreamEvent = {
  type: "tool_result";
  data: {
    content: ToolResult;
    kind?: "intermediate";
    timestamp?: string;
  };
};

/**
 * Event emitted when metadata is streamed.
 */
export type MetadataStreamEvent = {
  type: "metadata";
  data: {
    metadata: GenerationMetadata;
  };
};

/**
 * Event emitted when an error occurs during streaming.
 */
export type ErrorStreamEvent = {
  type: "error";
  data: {
    error_type?: string;
    message?: string;
    detail?: string;
  };
};

/**
 * Event emitted when the stream is complete.
 */
export type DoneStreamEvent = {
  type: "done";
  data?: Record<string, never>;
};

/**
 * A union of all possible events in a generation stream.
 */
export type GenerationStreamEvent =
  | MessagesStreamEvent
  | ThinkingStreamEvent
  | OutputStreamEvent
  | ToolCallStreamEvent
  | ToolResultStreamEvent
  | MetadataStreamEvent
  | ErrorStreamEvent
  | DoneStreamEvent;

/**
 * The current state of a diagram generation process.
 */
export type GenerationState = {
  messages: ChatMessage[];
  trace: GenerationTrace;
  error: string;
  statusMessage: string;
  done: boolean;
};
