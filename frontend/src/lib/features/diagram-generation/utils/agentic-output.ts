import type {
  AgenticOutput,
  AgenticStep,
  FinalStep,
  RawAgenticOutput,
  ToolCall,
  ToolResult,
} from "../types";

export function isToolCallContent(
  content: AgenticStep["content"],
): content is ToolCall {
  return (
    typeof content === "object" &&
    content !== null &&
    "id" in content &&
    "name" in content &&
    "parameters" in content
  );
}

export function isToolResultContent(
  content: AgenticStep["content"],
): content is ToolResult {
  return (
    typeof content === "object" &&
    content !== null &&
    "name" in content &&
    "success" in content &&
    "response" in content
  );
}

export function getToolResultCallId(content: ToolResult): string {
  return content.callId ?? content.call_id ?? "";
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

export function normalizeAgenticOutput(
  raw: RawAgenticOutput | null | undefined,
  fallbackFinalOutput = "",
): AgenticOutput | null {
  if (!raw) return null;

  const rawSteps = raw.steps ?? raw.generated ?? [];
  const finalStep = rawSteps.find((step): step is FinalStep => step.type === "final");
  const steps = rawSteps.filter(
    (step): step is Exclude<AgenticStep, FinalStep> => step.type !== "final",
  );

  const finalOutput =
    raw.finalOutput ?? raw.final_output ?? finalStep?.content ?? fallbackFinalOutput;

  return {
    steps,
    finalOutput,
    duration: raw.duration ?? finalStep?.duration,
    metadata: raw.metadata,
  };
}
