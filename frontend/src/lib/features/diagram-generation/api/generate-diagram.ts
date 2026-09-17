import type { GenerationStreamEvent, ModelOption } from "../types";
import { parseGenerationStreamLogText } from "../utils/generation-stream";

/**
 * Input parameters for the diagram generation process.
 */
export type GenerateDiagramInput = {
  /** The identifier or content of the dataset item to be used for generation. */
  datasetItem: string;
  /** The value of the currently selected model. */
  selectedModel: string;
  /** List of available model options to choose from. */
  models: ModelOption[];
  /** Number of few-shot examples to include in the prompt. */
  fewshot: number;
  /** Whether to use grammar-based prompting in the system prompt. */
  grammarPrompting: boolean;
  /** Whether to enable grammar-constrained decoding at the model level. */
  grammarConstrainedDecoding: boolean;
  /** Whether to enable agentic mode for tool-use generation. */
  agentic: boolean;
  /** Maximum number of tool iterations allowed in agentic mode. */
  maxIterations: number | string;
};

/**
 * Callbacks for handling events emitted during the diagram generation stream.
 */
export type StreamGenerateDiagramCallbacks = {
  /** Invoked whenever a new generation event is parsed from the stream. */
  onEvent: (event: GenerationStreamEvent) => void;
};

/**
 * Constructs the payload for the diagram generation API request.
 * 
 * @param input - The generation configuration and selected model.
 * @returns A payload object structured for the /api/diagrams/generate endpoint.
 */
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

/**
 * Streams the diagram generation process from the server.
 * 
 * @param input - The generation configuration.
 * @param callbacks - Event handlers for the generation stream.
 * @param signal - Optional signal to abort the request.
 * @throws Error if the server response is not ok or the stream is unavailable.
 * @returns A promise that resolves when the stream has been fully consumed.
 */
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

/**
 * Resolves the selected model from the provided input.
 * 
 * @param input - The generation input containing the model list and selection.
 * @returns The matched ModelOption.
 * @throws Error if no model matches the selected value.
 */
function selectedModelOrThrow(input: GenerateDiagramInput): ModelOption {
  const selectedModel = input.models.find(
    (model) => model.value === input.selectedModel,
  );

  if (!selectedModel) {
    throw new Error("Select a valid model before generating a diagram.");
  }

  return selectedModel;
}

/**
 * Reads an NDJSON stream and invokes the onEvent callback for each valid line.
 * 
 * @param body - The readable stream of bytes from the response.
 * @param onEvent - The callback to handle parsed generation events.
 * @returns A promise that resolves when the stream is exhausted.
 */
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

/**
 * Parses a single NDJSON line and emits the resulting event.
 * 
 * @param line - The raw text line from the stream.
 * @param onEvent - The callback to handle the parsed event.
 */
function emitNdjsonLine(
  line: string,
  onEvent: (event: GenerationStreamEvent) => void,
): void {
  if (!line.trim()) return;

  const [event] = parseGenerationStreamLogText(line);
  onEvent(event);
}

/**
 * Extracts a human-readable error message from the API response text.
 * 
 * @param text - The raw response body.
 * @param status - The HTTP status code.
 * @returns A formatted error message.
 */
function errorMessageFromResponse(text: string, status: number): string {
  if (!text.trim()) return `Generation failed with status ${status}`;

  try {
    const parsed = JSON.parse(text) as { message?: string; detail?: string };
    return parsed.message ?? parsed.detail ?? text;
  } catch {
    return text;
  }
}
