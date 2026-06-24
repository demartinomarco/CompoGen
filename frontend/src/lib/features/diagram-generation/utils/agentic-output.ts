import type {
  AgenticStep,
  AgenticTrace,
  GenerateDiagramResponse,
  GeneratedStep,
  LegacyFinalStep,
  OutputStep,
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

export function isAgenticStep(step: GeneratedStep): step is AgenticStep {
  return step.type !== "final";
}

export function isOutputStep(step: GeneratedStep): step is OutputStep {
  return step.type === "output";
}

export function isLegacyFinalStep(
  step: GeneratedStep,
): step is LegacyFinalStep {
  return step.type === "final";
}

export function extractDiagramText(value: string): string {
  const fencedPlantUml = value.match(/```plantuml\s*([\s\S]*?)```/i);
  if (fencedPlantUml?.[1]) return fencedPlantUml[1].trim();

  const fencedCode = value.match(/```\s*([\s\S]*?)```/);
  if (fencedCode?.[1]) return fencedCode[1].trim();

  return value.trim();
}

export function getLatestOutputContent(
  steps: GeneratedStep[] | undefined,
): string {
  if (!steps?.length) return "";

  const outputStep = [...steps].reverse().find(isOutputStep);
  if (outputStep) return outputStep.content;

  // Temporary fallback while old payloads still include `final`.
  const legacyFinalStep = [...steps].reverse().find(isLegacyFinalStep);
  return legacyFinalStep?.content ?? "";
}

export function toAgenticTrace(
  response: GenerateDiagramResponse | null | undefined,
): AgenticTrace | null {
  if (!response?.generated?.length) return null;

  const legacyFinalStep = [...response.generated]
    .reverse()
    .find(isLegacyFinalStep);

  return {
    steps: response.generated.filter(isAgenticStep),
    output: getLatestOutputContent(response.generated),
    duration: legacyFinalStep?.duration,
    metadata: response.metadata,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isGeneratedStepArray(value: unknown): value is GeneratedStep[] {
  return Array.isArray(value);
}

export function coerceGenerateDiagramResponse(
  value: unknown,
): GenerateDiagramResponse {
  if (isGeneratedStepArray(value)) {
    return { generated: value };
  }

  if (!isRecord(value)) {
    throw new Error("Expected a JSON object or an array of generated steps.");
  }

  if (isGeneratedStepArray(value.generated)) {
    return value as GenerateDiagramResponse;
  }

  if (typeof value.generated_text === "string") {
    return value as GenerateDiagramResponse;
  }

  throw new Error(
    "Could not find `generated` or `generated_text` in the imported response.",
  );
}

export function parseGenerateDiagramResponseText(
  text: string,
): GenerateDiagramResponse {
  const trimmed = text.trim();

  if (!trimmed) {
    throw new Error("Paste a JSON response or choose a JSON/text file first.");
  }

  try {
    return coerceGenerateDiagramResponse(JSON.parse(trimmed));
  } catch (error) {
    if (error instanceof SyntaxError) {
      throw new Error("The imported response is not valid JSON.");
    }

    throw error;
  }
}
