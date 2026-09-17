import type {
  ChatMessage,
  GenerationState,
  GenerationStep,
  GenerationStreamEvent,
  GenerationTrace,
  OutputStreamEvent,
  ToolCall,
  ToolResult,
} from "../types";

/**
 * Creates an initial empty generation trace.
 *
 * @returns A new GenerationTrace instance.
 */
export function createGenerationTrace(): GenerationTrace {
  return {
    steps: [],
    output: "",
    outputBestEffort: false,
  };
}

/**
 * Creates an initial generation state.
 *
 * @returns A new GenerationState instance.
 */
export function createGenerationState(): GenerationState {
  return {
    messages: [],
    trace: createGenerationTrace(),
    error: "",
    statusMessage: "Ready",
    done: false,
  };
}

/**
 * Applies a single generation stream event to the current state, returning a new updated state.
 *
 * @param state - The current generation state.
 * @param event - The event to apply.
 * @returns The updated generation state.
 */
export function applyGenerationEvent(
  state: GenerationState,
  event: GenerationStreamEvent,
): GenerationState {
  switch (event.type) {
    case "messages":
      return {
        ...state,
        messages: coerceMessages(event.data.messages),
        statusMessage: "Prompt sent",
      };

    case "thinking":
    case "tool_call":
    case "tool_result": {
      const step = eventToStep(event);
      if (!step) return state;

      return {
        ...state,
        trace: {
          ...state.trace,
          steps: [...state.trace.steps, step],
        },
        statusMessage: statusForStep(step),
      };
    }

    case "output":
      return applyOutputEvent(state, event);

    case "metadata":
      return {
        ...state,
        trace: {
          ...state.trace,
          metadata: event.data.metadata,
        },
      };

    case "error":
      return {
        ...state,
        error:
          event.data.message ||
          event.data.detail ||
          event.data.error_type ||
          "Generation stream failed.",
        statusMessage: "Generation failed",
        done: true,
      };

    case "done":
      return {
        ...state,
        statusMessage: "Done",
        done: true,
      };

    default:
      return state;
  }
}

/**
 * Reduces a sequence of generation stream events into a final generation state.
 *
 * @param events - An array of events to process.
 * @returns The final resulting state.
 */
export function reduceGenerationEvents(
  events: GenerationStreamEvent[],
): GenerationState {
  return events.reduce(applyGenerationEvent, createGenerationState());
}

/**
 * Parses a raw log string into an array of generation stream events.
 * Supports both NDJSON and JSON arrays.
 *
 * @param text - The raw log text.
 * @returns An array of parsed events.
 * @throws Error if the input text is empty or invalid.
 */
export function parseGenerationStreamLogText(
  text: string,
): GenerationStreamEvent[] {
  const trimmed = text.trim();

  if (!trimmed) {
    throw new Error("Paste an NDJSON stream log or choose a log file first.");
  }

  try {
    const parsed = JSON.parse(trimmed);

    if (Array.isArray(parsed)) {
      return parsed.map((value, index) => coerceStreamEvent(value, index + 1));
    }

    return [coerceStreamEvent(parsed, 1)];
  } catch {
    const lines = trimmed
      .split(/\r?\n/)
      .filter((line) => line.trim().length > 0);
    return lines.map((line, index) => parseStreamEventJson(line, index + 1));
  }
}

/**
 * Extracts the diagram content from a string, prioritizing PlantUML fenced blocks,
 * then general code blocks.
 *
 * @param value - The input text.
 * @returns The extracted diagram text.
 */
export function extractDiagramText(value: string): string {
  const fencedPlantUml = value.match(/```plantuml\s*([\s\S]*?)```/i);
  if (fencedPlantUml?.[1]) return fencedPlantUml[1].trim();

  const fencedCode = value.match(/```\s*([\s\S]*?)```/);
  if (fencedCode?.[1]) return fencedCode[1].trim();

  return value.trim();
}

/**
 * Type guard to determine if a generation step's content is a tool call.
 *
 * @param content - The content to check.
 * @returns True if the content is a ToolCall.
 */
export function isToolCallContent(
  content: GenerationStep["content"],
): content is ToolCall {
  return (
    typeof content === "object" &&
    content !== null &&
    "id" in content &&
    "name" in content &&
    "parameters" in content
  );
}

/**
 * Type guard to determine if a generation step's content is a tool result.
 *
 * @param content - The content to check.
 * @returns True if the content is a ToolResult.
 */
export function isToolResultContent(
  content: GenerationStep["content"],
): content is ToolResult {
  return (
    typeof content === "object" &&
    content !== null &&
    "name" in content &&
    "success" in content &&
    "response" in content
  );
}

/**
 * Extracts the call identifier from a tool result, handling both camelCase and snake_case naming.
 *
 * @param content - The tool result object.
 * @returns The call ID string.
 */
export function getToolResultCallId(content: ToolResult): string {
  return content.callId ?? content.call_id ?? "";
}

/**
 * Formats a tool parameter value for display, ensuring newlines are preserved in strings.
 *
 * @param value - The value to format.
 * @returns The formatted string.
 */
export function formatParameterValue(value: unknown): string {
  if (typeof value === "string") {
    return value.replace(/\\n/g, "\n");
  }

  return JSON.stringify(value, null, 2);
}

/**
 * Formats an unknown value as a pretty-printed JSON string with preserved newlines.
 *
 * @param value - The value to format.
 * @returns The formatted JSON string.
 */
export function formatObject(value: unknown): string {
  return JSON.stringify(value, null, 2).replace(/\\n/g, "\n");
}

function applyOutputEvent(
  state: GenerationState,
  event: OutputStreamEvent,
): GenerationState {
  const content = stringifyContent(event.data.content);
  const timestamp = event.data.timestamp ?? new Date().toISOString();

  if (event.data.kind === "result") {
    return {
      ...state,
      trace: {
        ...state.trace,
        output: content,
        outputBestEffort: Boolean(event.data.best_effort),
        outputSource: event.data.source,
        duration: event.data.duration,
      },
      statusMessage: event.data.best_effort
        ? "Best-effort diagram extracted"
        : "Output generated",
    };
  }

  return {
    ...state,
    trace: {
      ...state.trace,
      steps: [
        ...state.trace.steps,
        {
          type: "output",
          content,
          timestamp,
        },
      ],
    },
    statusMessage: "Model output received",
  };
}

function eventToStep(event: GenerationStreamEvent): GenerationStep | null {
  if (
    event.type !== "thinking" &&
    event.type !== "tool_call" &&
    event.type !== "tool_result"
  ) {
    return null;
  }

  const timestamp = event.data.timestamp ?? new Date().toISOString();

  if (event.type === "thinking") {
    return {
      type: "thinking",
      content: stringifyContent(event.data.content),
      timestamp,
    };
  }

  if (event.type === "tool_call") {
    return {
      type: "tool_call",
      content: coerceToolCall(event.data.content),
      timestamp,
    };
  }

  return {
    type: "tool_result",
    content: coerceToolResult(event.data.content),
    timestamp,
  };
}

function statusForStep(step: GenerationStep): string {
  if (step.type === "thinking") return "Reasoning";
  if (step.type === "output") return "Model output received";
  if (step.type === "tool_call") return `Running ${step.content.name}`;
  if (step.type === "tool_result") return `${step.content.name} finished`;
  return "Generating";
}

function coerceMessages(value: unknown): ChatMessage[] {
  if (!Array.isArray(value)) return [];

  return value.filter(isRecord).map((message) => ({
    role: coerceRole(message.role),
    content: stringifyContent(message.content),
  }));
}

function coerceRole(value: unknown): ChatMessage["role"] {
  if (value === "system" || value === "assistant" || value === "user") {
    return value;
  }

  return "assistant";
}

function coerceToolCall(value: unknown): ToolCall {
  const record = isRecord(value) ? value : {};

  return {
    id: stringifyContent(record.id ?? record.call_id ?? ""),
    name: stringifyContent(record.name ?? "unknown_tool"),
    parameters: isRecord(record.parameters)
      ? record.parameters
      : isRecord(record.arguments)
        ? record.arguments
        : {},
  };
}

function coerceToolResult(value: unknown): ToolResult {
  const record = isRecord(value) ? value : {};

  return {
    callId: stringifyContent(record.callId ?? record.call_id ?? ""),
    name: stringifyContent(record.name ?? "unknown_tool"),
    success: Boolean(record.success),
    response: record.response ?? record.content ?? {},
  };
}

function parseStreamEventJson(
  line: string,
  lineNumber: number,
): GenerationStreamEvent {
  return coerceStreamEvent(
    parseJson(line, `Line ${lineNumber} is not valid JSON.`),
    lineNumber,
  );
}

function coerceStreamEvent(
  value: unknown,
  index: number,
): GenerationStreamEvent {
  if (!isRecord(value) || typeof value.type !== "string") {
    throw new Error(
      `Stream event ${index} must be an object with a string \`type\`.`,
    );
  }

  const data = isRecord(value.data) ? value.data : {};

  switch (value.type) {
    case "messages":
      return {
        type: "messages",
        data: {
          messages: coerceMessages(data.messages),
        },
      };

    case "thinking":
      return {
        type: "thinking",
        data: {
          content: stringifyContent(data.content),
          kind: data.kind === "intermediate" ? "intermediate" : undefined,
          timestamp: maybeString(data.timestamp),
        },
      };

    case "output":
      return {
        type: "output",
        data: {
          content: stringifyContent(data.content),
          kind: data.kind === "result" ? "result" : "intermediate",
          best_effort: Boolean(data.best_effort),
          source: maybeString(data.source),
          duration:
            typeof data.duration === "number" ? data.duration : undefined,
          timestamp: maybeString(data.timestamp),
        },
      };

    case "tool_call":
      return {
        type: "tool_call",
        data: {
          content: coerceToolCall(data.content),
          kind: data.kind === "intermediate" ? "intermediate" : undefined,
          timestamp: maybeString(data.timestamp),
        },
      };

    case "tool_result":
      return {
        type: "tool_result",
        data: {
          content: coerceToolResult(data.content),
          kind: data.kind === "intermediate" ? "intermediate" : undefined,
          timestamp: maybeString(data.timestamp),
        },
      };

    case "metadata":
      return {
        type: "metadata",
        data: {
          metadata: isRecord(data.metadata) ? data.metadata : {},
        },
      };

    case "error":
      return {
        type: "error",
        data: {
          error_type: maybeString(data.error_type),
          message: maybeString(data.message),
          detail: maybeString(data.detail),
        },
      };

    case "done":
      return { type: "done", data: {} };

    default:
      throw new Error(`Unsupported stream event type: ${value.type}`);
  }
}

function parseJson(text: string, message: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(message);
  }
}

function stringifyContent(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "";
  return JSON.stringify(value, null, 2);
}

function maybeString(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
