/**
 * Generation stream handling: SSE parsing and the reducer that turns events into UI state.
 *
 * Wire format of the generation service (M1, `GenerationEvent` in
 * `backend/src/uml_generator/domains/contracts/generation.py`), relayed by the gateway: each SSE message is
 * `event: <type>` + `data: {"type": <type>, "data": {...}}` with
 *   status       {stage: resolved / examples / prompt / generating / output_selected, message, config?,
 *                 adjustments?, examples?, excluded_item_ids?, messages?, prompt_text?, rule?}
 *   thinking     {content, kind?, timestamp?}
 *   tool_call    {content: {id, name, parameters}, kind?, timestamp?}
 *   tool_result  {content: {callId, name, success, response}, kind?, timestamp?}
 *   output       {content, kind: result / intermediate, best_effort, source?, duration?, timestamp?}
 *   record       {record: GenerationRecord}           terminal
 *   error        {error_type, message, detail?, status_code?}   terminal
 * Event payloads are normalized to the record's trace step shapes (`ThinkingStep`, `ToolCallStep`, ...).
 * The legacy NDJSON stream of the old `/v1/diagrams/generate` uses the same envelope and is accepted too.
 * Extensions tolerated (not sent by M1): `delta: true` on thinking/output appends to the previous step.
 */
import type {
  Adjustment,
  ExampleUsed,
  GenerationRecord,
  GenerationRequest,
  TokenUsageInfo,
  TraceStep,
} from "$lib/api/schema";
import { extractPlantUml } from "$lib/plantuml/parse";

export type StreamEvent = { type: string; data: Record<string, unknown> };

export type GenerationState = {
  steps: TraceStep[];
  output: string;
  diagram: string;
  record: GenerationRecord | null;
  config: GenerationRequest | null;
  adjustments: Adjustment[];
  excludedItemIds: string[];
  examples: ExampleUsed[];
  tokenUsage: TokenUsageInfo | null;
  stopReason: string | null;
  /** Agentic runs: the rule that chose the final output (`output_selected` status, record `output_rule`). */
  outputRule: string | null;
  /** G13: text the model is generating right now (`delta` events); cleared by the authoritative
   * `thinking` / `output` / `record` events that follow. A preview only. */
  live: { thinking: string; output: string };
  error: string;
  status: string;
  done: boolean;
};

export function createGenerationState(): GenerationState {
  return {
    steps: [],
    output: "",
    diagram: "",
    record: null,
    config: null,
    adjustments: [],
    excludedItemIds: [],
    examples: [],
    tokenUsage: null,
    stopReason: null,
    outputRule: null,
    live: { thinking: "", output: "" },
    error: "",
    status: "Ready",
    done: false,
  };
}

/**
 * Error state for a run that threw before or during streaming. Merges onto
 * the state the current run has reached so far — with the store's per-run
 * reset that can never be another run's trace (G9).
 */
export function failureState(
  state: GenerationState,
  error: string,
): GenerationState {
  return { ...state, error, status: "Generation failed", done: true };
}

/** Incremental SSE parser (WHATWG event-stream format). Feed text chunks, get complete events. */
export class SseParser {
  private buffer = "";

  push(chunk: string): StreamEvent[] {
    this.buffer += chunk;
    const events: StreamEvent[] = [];
    let index: number;
    while ((index = this.buffer.search(/\r?\n\r?\n/)) >= 0) {
      const block = this.buffer.slice(0, index);
      this.buffer = this.buffer.slice(index).replace(/^\r?\n\r?\n/, "");
      const event = parseBlock(block);
      if (event) events.push(event);
    }
    return events;
  }

  flush(): StreamEvent[] {
    const rest = this.buffer;
    this.buffer = "";
    const event = rest.trim() ? parseBlock(rest) : null;
    return event ? [event] : [];
  }
}

function parseBlock(block: string): StreamEvent | null {
  let name = "";
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    const value = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") name = value;
    else if (field === "data") data.push(value);
  }
  if (!name && data.length === 0) {
    // NDJSON fallback: a bare JSON line.
    return coerceEvent(safeJson(block.trim()), "");
  }
  return coerceEvent(safeJson(data.join("\n")), name);
}

/** Parses one NDJSON line (legacy stream). */
export function parseNdjsonLine(line: string): StreamEvent | null {
  return line.trim() ? coerceEvent(safeJson(line.trim()), "") : null;
}

function coerceEvent(payload: unknown, name: string): StreamEvent | null {
  if (!isRecord(payload)) {
    return name ? { type: name, data: {} } : null;
  }
  // {type, data} envelope (M1 SSE and legacy NDJSON)
  if (typeof payload.type === "string" && isRecord(payload.data)) {
    return { type: payload.type, data: legacyData(payload.type, payload.data) };
  }
  const type = name || (typeof payload.type === "string" ? payload.type : "");
  return type ? { type, data: payload } : null;
}

/** Maps the old NDJSON payloads (`data.content` holding the step) to the contract step shapes. */
function legacyData(
  type: string,
  data: Record<string, unknown>,
): Record<string, unknown> {
  const content = data.content;
  if (type === "tool_call" && isRecord(content)) {
    return {
      type,
      id: content.id ?? "",
      name: content.name ?? "tool",
      arguments: content.parameters ?? content.arguments ?? {},
      timestamp: data.timestamp,
    };
  }
  if (type === "tool_result" && isRecord(content)) {
    return {
      type,
      call_id: content.callId ?? content.call_id ?? "",
      name: content.name ?? "tool",
      success: Boolean(content.success),
      result: isRecord(content.response)
        ? content.response
        : { value: content.response },
      timestamp: data.timestamp,
    };
  }
  if (type === "output" && data.kind !== "intermediate") {
    return { ...data, final: true };
  }
  if (type === "record" && isRecord(data.record)) return data.record;
  if (type === "metadata" && isRecord(data.metadata)) return data.metadata;
  return data;
}

export function applyEvent(
  state: GenerationState,
  event: StreamEvent,
): GenerationState {
  const d = event.data;
  const now = new Date().toISOString();
  switch (event.type) {
    case "status":
    case "start":
    case "messages":
      return {
        ...state,
        config: (d.config as GenerationRequest) ?? state.config,
        adjustments: (d.adjustments as Adjustment[]) ?? state.adjustments,
        excludedItemIds:
          (d.excluded_item_ids as string[]) ?? state.excludedItemIds,
        examples: (d.examples as ExampleUsed[]) ?? state.examples,
        outputRule: typeof d.rule === "string" ? d.rule : state.outputRule,
        status:
          typeof d.message === "string" && d.message
            ? d.message
            : "Prompt sent",
      };
    case "delta": {
      const content = str(d.content);
      if (!content) return state;
      const thinking = d.channel === "thinking";
      return {
        ...state,
        live: thinking
          ? { ...state.live, thinking: state.live.thinking + content }
          : { ...state.live, output: state.live.output + content },
        status: thinking ? "Reasoning" : "Writing the diagram",
      };
    }
    case "thinking": {
      state = { ...state, live: { ...state.live, thinking: "" } };
      const content = str(d.content);
      const last = state.steps.at(-1);
      if (d.delta && last?.type === "thinking") {
        const steps = [...state.steps];
        steps[steps.length - 1] = { ...last, content: last.content + content };
        return { ...state, steps, status: "Reasoning" };
      }
      return {
        ...state,
        steps: [
          ...state.steps,
          { type: "thinking", content, timestamp: str(d.timestamp) || now },
        ],
        status: "Reasoning",
      };
    }
    case "tool_call":
      return {
        ...state,
        steps: [
          ...state.steps,
          {
            type: "tool_call",
            id: str(d.id),
            name: str(d.name) || "tool",
            arguments: isRecord(d.arguments) ? d.arguments : {},
            timestamp: str(d.timestamp) || now,
          },
        ],
        status: `Running ${str(d.name)}`,
      };
    case "tool_result":
      return {
        ...state,
        steps: [
          ...state.steps,
          {
            type: "tool_result",
            call_id: str(d.call_id),
            name: str(d.name) || "tool",
            success: d.success !== false,
            result: isRecord(d.result) ? d.result : {},
            timestamp: str(d.timestamp) || now,
          },
        ],
        status: `${str(d.name)} finished`,
      };
    case "output": {
      state = { ...state, live: { thinking: "", output: "" } };
      const content = str(d.content);
      if (d.final) {
        return {
          ...state,
          output: content,
          diagram: extractPlantUml(content),
          status: "Output generated",
        };
      }
      const last = state.steps.at(-1);
      let steps: TraceStep[];
      if (d.delta && last?.type === "output") {
        steps = [...state.steps];
        steps[steps.length - 1] = { ...last, content: last.content + content };
      } else {
        steps = [
          ...state.steps,
          { type: "output", content, timestamp: str(d.timestamp) || now },
        ];
      }
      const output = (steps.at(-1) as { content: string }).content;
      return {
        ...state,
        steps,
        output,
        diagram: extractPlantUml(output),
        status: "Model output received",
      };
    }
    case "metadata":
      return {
        ...state,
        tokenUsage: (d.token_usage as TokenUsageInfo) ?? state.tokenUsage,
        stopReason: (d.stop_reason as string) ?? state.stopReason,
      };
    case "record": {
      const record = d as unknown as GenerationRecord;
      return {
        ...state,
        record,
        steps: record.trace?.length
          ? (record.trace as TraceStep[])
          : state.steps,
        diagram: record.diagram ?? state.diagram,
        output: record.raw_output ?? state.output,
        adjustments: record.adjustments?.length
          ? record.adjustments
          : state.adjustments,
        excludedItemIds: record.excluded_item_ids?.length
          ? record.excluded_item_ids
          : state.excludedItemIds,
        examples: record.examples?.length ? record.examples : state.examples,
        tokenUsage: record.token_usage ?? state.tokenUsage,
        stopReason: record.stop_reason ?? state.stopReason,
        outputRule: record.output_rule ?? state.outputRule,
        config: record.config ?? state.config,
        live: { thinking: "", output: "" },
        status: record.best_effort ? "Done (best-effort diagram)" : "Done",
        done: true,
      };
    }
    case "error":
      return {
        ...state,
        live: { thinking: "", output: "" },
        error: errorMessage(d),
        status: "Generation failed",
        done: true,
      };
    case "done":
      return {
        ...state,
        status: state.error ? state.status : "Done",
        done: true,
      };
    default:
      return state;
  }
}

export function errorMessage(d: unknown): string {
  if (!isRecord(d)) return "Generation failed.";
  if (Array.isArray(d.violations) && d.violations.length) {
    return d.violations
      .map((v) => (isRecord(v) ? str(v.message) : ""))
      .filter(Boolean)
      .join(" ");
  }
  if (typeof d.message === "string" && d.message) return d.message;
  if (typeof d.detail === "string") return d.detail;
  if (Array.isArray(d.detail))
    return d.detail.map((x) => (isRecord(x) ? str(x.msg) : "")).join("; ");
  return str(d.message) || str(d.error_type) || "Generation failed.";
}

/**
 * Runs a generation through the BFF and feeds every event to `onState`.
 * Throws `AbortError` when `signal` aborts.
 */
export async function streamGeneration(
  request: GenerationRequest,
  onState: (state: GenerationState) => void,
  signal: AbortSignal,
  fetchImpl: typeof fetch = fetch,
): Promise<GenerationState> {
  let state = createGenerationState();
  state = { ...state, status: "Connecting" };
  onState(state);
  const response = await fetchImpl("/api/v1/generate", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      accept: "text/event-stream",
    },
    body: JSON.stringify(request),
    signal,
  });
  const contentType = response.headers.get("content-type") ?? "";
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => ({}));
    const retry = response.headers.get("retry-after");
    let message = errorMessage(body);
    if (response.status === 429)
      message = `Rate limit reached.${retry ? ` Retry in ${retry} s.` : ""}`;
    state = {
      ...state,
      adjustments: isRecord(body)
        ? ((body.adjustments as Adjustment[]) ?? [])
        : [],
      error: message || `Request failed (${response.status})`,
      status: "Generation failed",
      done: true,
    };
    onState(state);
    return state;
  }
  if (contentType.includes("application/json")) {
    const record = (await response.json()) as GenerationRecord;
    state = applyEvent(state, { type: "record", data: record as never });
    state = applyEvent(state, { type: "done", data: {} });
    onState(state);
    return state;
  }
  const ndjson = contentType.includes("ndjson");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  let pending = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    let events: StreamEvent[];
    if (ndjson) {
      pending += value;
      const lines = pending.split(/\r?\n/);
      pending = lines.pop() ?? "";
      events = lines.map(parseNdjsonLine).filter((e) => e !== null);
    } else {
      events = parser.push(value);
    }
    for (const event of events) state = applyEvent(state, event);
    onState(state);
  }
  const rest = ndjson
    ? [parseNdjsonLine(pending)].filter((e) => e !== null)
    : parser.flush();
  for (const event of rest) state = applyEvent(state, event);
  if (!state.done)
    // No terminal `record`/`error` event: the connection dropped before the result.
    state = {
      ...state,
      done: true,
      error:
        state.error ||
        "The generation stream ended before the result arrived. Try again.",
      status: "Generation failed",
    };
  onState(state);
  return state;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text ? { content: text } : null;
  }
}

function str(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "";
  return JSON.stringify(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Human-readable description of the agentic output-selection rule (M4). */
export function outputRuleLabel(rule: string | null | undefined): string {
  if (!rule) return "";
  const labels: Record<string, string> = {
    final_answer: "the model's final answer",
    last_valid_evaluated_candidate:
      "the last candidate that evaluate_diagram found syntactically valid (the final answer had no diagram)",
    last_candidate:
      "the last diagram candidate (no final diagram, none checked valid)",
    model_stop: "the model's final answer",
    best_effort_complete_diagram_candidate:
      "the last complete diagram candidate",
    best_effort_last_valid_diagram:
      "the last candidate that passed syntax_check",
    best_effort_latest_diagram_candidate: "the latest diagram candidate",
    best_effort_extracted_output: "a diagram extracted from the generated text",
    best_effort_empty_output: "nothing usable (no diagram found)",
  };
  return labels[rule] ?? rule;
}
