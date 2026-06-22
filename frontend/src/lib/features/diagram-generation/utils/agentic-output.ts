import type {
  AgenticStep,
  ToolCall,
  ToolResult,
} from "$lib/data/agenticExample";

export function isToolCallContent(
  content: AgenticStep["content"],
): content is ToolCall {
  return (
    typeof content === "object" &&
    content !== null &&
    "id" in content &&
    "parameters" in content
  );
}

export function isToolResultContent(
  content: AgenticStep["content"],
): content is ToolResult {
  return (
    typeof content === "object" &&
    content !== null &&
    "callId" in content &&
    "success" in content &&
    "response" in content
  );
}

export function formatParameterValue(value: unknown): string {
  if (typeof value === "string") {
    return value.replace(/\\n/g, "\n");
  }

  return JSON.stringify(value, null, 2);
}

export function formatObject(value: unknown): string {
  return JSON.stringify(value, null, 2).replace(/\\n/g, "\n");
}
