/**
 * E2: runs an evaluation with `Accept: text/event-stream` so every metric shows up as soon as it is
 * computed. Wire format (backend `EvaluationEvent`): `started` {metrics}, one `metric` per finished
 * metric (completion order), then exactly one `report` (the full report, request order) or `error`.
 * A plain JSON response (older gateway, mock without streaming) is accepted as the final report.
 */
import {
  SseParser,
  errorMessage,
  type StreamEvent,
} from "$lib/generation/stream";
import type {
  EvaluationReport,
  EvaluationRequest,
  MetricResult,
} from "$lib/api/schema";

export type EvaluationProgress = {
  /** Partial report while running (results in request order), the final one when done. */
  report: EvaluationReport | null;
  /** Metrics still being computed. */
  pending: string[];
  /** Request order of the metrics (from `started`); results are kept in it. */
  order: string[];
  error: string;
  done: boolean;
};

export function createProgress(): EvaluationProgress {
  return { report: null, pending: [], order: [], error: "", done: false };
}

/** Pure reducer of one stream event. */
export function applyEvaluationEvent(
  state: EvaluationProgress,
  event: StreamEvent,
  request: EvaluationRequest,
): EvaluationProgress {
  switch (event.type) {
    case "started": {
      const metrics = (event.data.metrics as string[] | undefined) ?? [];
      return {
        ...state,
        pending: metrics,
        order: metrics,
        report: { request, results: [] } as EvaluationReport,
      };
    }
    case "metric": {
      const result = event.data as unknown as MetricResult;
      const order = state.order;
      const results = [
        ...(state.report?.results ?? []).filter(
          (r) => r.metric !== result.metric,
        ),
        result,
      ].sort((a, b) => rank(order, a.metric) - rank(order, b.metric));
      return {
        ...state,
        pending: state.pending.filter((m) => m !== result.metric),
        report: {
          ...(state.report ?? { request }),
          results,
        } as EvaluationReport,
      };
    }
    case "report":
      return {
        ...state,
        report: event.data as unknown as EvaluationReport,
        pending: [],
        done: true,
      };
    case "error":
      return {
        ...state,
        pending: [],
        error: message(event.data),
        done: true,
      };
    default:
      return state;
  }
}

/** The shared error formatter falls back to a generation-specific text; use ours instead. */
function message(data: unknown, fallback = "The evaluation failed."): string {
  const text = errorMessage(data);
  return text && text !== "Generation failed." ? text : fallback;
}

function rank(order: string[], metric: string): number {
  const i = order.indexOf(metric);
  return i < 0 ? order.length : i;
}

/** Runs one evaluation through the BFF, reporting every intermediate state. */
export async function streamEvaluation(
  request: EvaluationRequest,
  onProgress: (state: EvaluationProgress) => void,
  signal?: AbortSignal,
  fetchImpl: typeof fetch = fetch,
): Promise<EvaluationProgress> {
  let state = createProgress();
  const response = await fetchImpl("/api/v1/evaluate", {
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
    const error =
      response.status === 429
        ? `Rate limit reached.${retry ? ` Retry in ${retry} s.` : ""}`
        : message(body, `Request failed (${response.status})`);
    state = {
      ...state,
      error,
      done: true,
    };
    onProgress(state);
    return state;
  }
  if (!contentType.includes("event-stream")) {
    state = applyEvaluationEvent(
      state,
      { type: "report", data: await response.json() },
      request,
    );
    onProgress(state);
    return state;
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const event of parser.push(value))
      state = applyEvaluationEvent(state, event, request);
    onProgress(state);
  }
  for (const event of parser.flush())
    state = applyEvaluationEvent(state, event, request);
  if (!state.done)
    state = {
      ...state,
      pending: [],
      done: true,
      error:
        "The evaluation stream ended before the report arrived. Try again.",
    };
  onProgress(state);
  return state;
}
