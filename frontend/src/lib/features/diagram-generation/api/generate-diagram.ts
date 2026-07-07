import { datasetItems } from "../data/dataset-items";
import { models } from "../data/models";
import type { GenerationStreamEvent } from "../types";
import { parseGenerationStreamLogText } from "../utils/generation-stream";

export type GenerateDiagramInput = {
  datasetItem: string;
  selectedModel: string;
  fewshot: number;
  grammarPrompting: boolean;
  agentic: boolean;
  maxIterations: number | string;
};

export type StreamGenerateDiagramCallbacks = {
  onEvent: (event: GenerationStreamEvent) => void;
};

function toBackendDatasetItem(value: string): string {
  if (value.includes("/")) return value;

  const item = datasetItems.find((datasetItem) => datasetItem.value === value);

  if (!item) return value || "lissa/bbb";

  return `${item.group.toLowerCase()}/${item.value}`;
}

function getModelPath(model: string): string {
  return (
    models.find((modelOption) => modelOption.value === model)?.modelPath ??
    `./models/${model}.gguf`
  );
}

export function buildGenerateDiagramPayload(input: GenerateDiagramInput) {
  const maxToolIterations = Number(input.maxIterations) || 4;

  return {
    task_type: "generation",
    prompt_format: "chat",
    model_host: "llamacpp",
    model: input.selectedModel,
    few_shot_k: input.fewshot,
    grammar_prompting: input.grammarPrompting,
    dataset_item: toBackendDatasetItem(input.datasetItem),
    seed: 0,
    supports_system_prompt: true,
    ...(input.agentic
      ? {
          agentic: {
            mode: "model_tools",
            max_tool_iterations: maxToolIterations,
          },
        }
      : {}),
    llamacpp: {
      model_path: getModelPath(input.selectedModel),
      n_ctx: 8192,
      n_threads: 8,
      n_gpu_layers: 99,
      server_jinja: true,
      server_reasoning_format: "deepseek",
      temperature: 0.3,
      top_k: 1,
      max_new_tokens: 40960,
      repeat_penalty: 1.15,
      repeat_last_n: 256,
      parse_tool_calls: true,
      enable_thinking: input.agentic,
      preserve_thinking: input.agentic,
    },
  };
}

export async function streamGenerateDiagram(
  input: GenerateDiagramInput,
  callbacks: StreamGenerateDiagramCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/diagrams/generate", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      accept: "application/x-ndjson",
    },
    body: JSON.stringify(buildGenerateDiagramPayload(input)),
    signal,
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(errorMessageFromResponse(errorText, response.status));
  }

  if (!response.body) {
    throw new Error("The browser did not provide a readable response stream.");
  }

  await readNdjsonStream(response.body, callbacks.onEvent);
}

async function readNdjsonStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: GenerationStreamEvent) => void,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });

    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      emitNdjsonLine(line, onEvent);
    }

    if (done) break;
  }

  emitNdjsonLine(buffer, onEvent);
}

function emitNdjsonLine(
  line: string,
  onEvent: (event: GenerationStreamEvent) => void,
): void {
  if (!line.trim()) return;

  const [event] = parseGenerationStreamLogText(line);
  onEvent(event);
}

function errorMessageFromResponse(text: string, status: number): string {
  if (!text.trim()) return `Generation failed with status ${status}`;

  try {
    const parsed = JSON.parse(text) as { message?: string; detail?: string };
    return parsed.message ?? parsed.detail ?? text;
  } catch {
    return text;
  }
}
