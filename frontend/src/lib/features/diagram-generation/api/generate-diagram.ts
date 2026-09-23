import type { GenerationStreamEvent, ModelOption } from "../types";
import { parseGenerationStreamLogText } from "../utils/generation-stream";

export type GenerateDiagramInput = {
  datasetItem: string;
  selectedModel: string;
  models: ModelOption[];
  fewshot: number;
  grammarPrompting: boolean;
  grammarConstrainedDecoding: boolean;
  agentic: boolean;
  maxIterations: number | string;
};

export type StreamGenerateDiagramCallbacks = {
  onEvent: (event: GenerationStreamEvent) => void;
};

export function buildGenerateDiagramPayload(input: GenerateDiagramInput) {
  const maxToolIterations = Number(input.maxIterations) || 4;
  const selectedModel = selectedModelOrThrow(input);

  return {
    task_type: "generation",
    prompt_format: "chat",
    model_host: selectedModel.modelHost,
    model: selectedModel.model,
    few_shot_k: input.fewshot,
    grammar_prompting: input.grammarPrompting,
    dataset_item: input.datasetItem,
    seed: 0,
    supports_system_prompt: true,
    ...(input.agentic
      ? {
          agentic: {
            mode: "model_tools",
            max_tool_iterations: maxToolIterations,
            embedding_model: "Qwen/Qwen3-Embedding-4B",
          },
        }
      : {}),
    ...(selectedModel.modelHost === "llamacpp"
      ? {
          llamacpp: {
            model_path: `./models/${selectedModel.model}.gguf`,
            grammar_constrained_generation: input.grammarConstrainedDecoding,
            grammar_path: "./resources/prompt/generation/grammar.gbnf",
            n_ctx: 32768,
            n_threads: 8,
            n_gpu_layers: 99,
            server_jinja: true,
            server_reasoning_format: "deepseek",
            temperature: 0,
            top_k: 1,
            max_new_tokens: 40960,
            repeat_penalty: 1.15,
            repeat_last_n: 256,
            parse_tool_calls: true,
            enable_thinking: input.grammarConstrainedDecoding ? false : true,
            preserve_thinking: input.grammarConstrainedDecoding ? false : true,
          },
        }
      : {}),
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

function selectedModelOrThrow(input: GenerateDiagramInput): ModelOption {
  const selectedModel = input.models.find(
    (model) => model.value === input.selectedModel,
  );

  if (!selectedModel) {
    throw new Error("Select a valid model before generating a diagram.");
  }

  return selectedModel;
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
