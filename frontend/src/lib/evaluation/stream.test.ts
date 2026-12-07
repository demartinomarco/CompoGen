import { describe, expect, it } from "vitest";
import type { EvaluationRequest, MetricResult } from "$lib/api/schema";
import {
  applyEvaluationEvent,
  createProgress,
  streamEvaluation,
  type EvaluationProgress,
} from "./stream";
import { evaluationStream } from "$lib/server/mock/evaluate";

const request = {
  candidate: "@startuml\n@enduml",
  metrics: ["syntax", "embedding_spec", "heuristics"],
} as EvaluationRequest;

const result = (metric: string): MetricResult =>
  ({
    metric,
    family: "syntactic",
    mode: "intrinsic",
    status: "ok",
  }) as MetricResult;

function run(events: { type: string; data: Record<string, unknown> }[]) {
  return events.reduce<EvaluationProgress>(
    (s, e) => applyEvaluationEvent(s, e, request),
    createProgress(),
  );
}

describe("applyEvaluationEvent", () => {
  it("started: empty partial report and every metric pending", () => {
    const s = run([{ type: "started", data: { metrics: request.metrics } }]);
    expect(s.report?.results).toEqual([]);
    expect(s.pending).toEqual(["syntax", "embedding_spec", "heuristics"]);
    expect(s.done).toBe(false);
  });

  it("metric events arrive in completion order but are kept in request order", () => {
    const s = run([
      { type: "started", data: { metrics: request.metrics } },
      { type: "metric", data: result("heuristics") as never },
      { type: "metric", data: result("syntax") as never },
    ]);
    expect(s.report?.results.map((r) => r.metric)).toEqual([
      "syntax",
      "heuristics",
    ]);
    expect(s.pending).toEqual(["embedding_spec"]);
  });

  it("a duplicate metric event replaces the earlier result", () => {
    const s = run([
      { type: "started", data: { metrics: ["syntax"] } },
      { type: "metric", data: result("syntax") as never },
      {
        type: "metric",
        data: { ...result("syntax"), status: "error" } as never,
      },
    ]);
    expect(s.report?.results).toHaveLength(1);
    expect(s.report?.results[0].status).toBe("error");
  });

  it("report replaces the partial report and ends the run", () => {
    const final = { id: "r1", request, results: [result("syntax")] };
    const s = run([
      { type: "started", data: { metrics: ["syntax"] } },
      { type: "report", data: final as never },
    ]);
    expect(s.report).toEqual(final);
    expect(s.pending).toEqual([]);
    expect(s.done).toBe(true);
  });

  it("error ends the run with the message", () => {
    const s = run([
      { type: "started", data: { metrics: ["syntax"] } },
      { type: "error", data: { message: "boom" } },
    ]);
    expect(s).toMatchObject({ error: "boom", done: true, pending: [] });
  });
});

describe("streamEvaluation", () => {
  it("reports every intermediate state of the mock stream", async () => {
    const states: EvaluationProgress[] = [];
    const fetchImpl = (async () =>
      evaluationStream(request, undefined, 0)) as unknown as typeof fetch;
    const final = await streamEvaluation(
      request,
      (s) => states.push(structuredClone(s)),
      undefined,
      fetchImpl,
    );
    expect(final.done).toBe(true);
    expect(final.error).toBe("");
    expect(final.report?.id).toBeTruthy();
    expect(final.report?.results.map((r) => r.metric)).toEqual(request.metrics);
    // At least one partial state had results and still-pending metrics.
    expect(
      states.some((s) => s.pending.length > 0 && s.report?.results.length),
    ).toBe(true);
  });

  it("accepts a plain JSON report", async () => {
    const report = { id: "x", request, results: [result("syntax")] };
    const fetchImpl = (async () =>
      new Response(JSON.stringify(report), {
        headers: { "content-type": "application/json" },
      })) as unknown as typeof fetch;
    const final = await streamEvaluation(
      request,
      () => {},
      undefined,
      fetchImpl,
    );
    expect(final).toMatchObject({ done: true, error: "", report });
  });

  it("turns HTTP errors into a message", async () => {
    const fetchImpl = (async () =>
      new Response(JSON.stringify({ detail: "Unknown dataset item" }), {
        status: 422,
        headers: { "content-type": "application/json" },
      })) as unknown as typeof fetch;
    const final = await streamEvaluation(
      request,
      () => {},
      undefined,
      fetchImpl,
    );
    expect(final).toMatchObject({ done: true, error: "Unknown dataset item" });
  });

  it("flags a stream that ends without a report", async () => {
    const body =
      'event: started\ndata: {"type":"started","data":{"metrics":["syntax"]}}\n\n';
    const fetchImpl = (async () =>
      new Response(body, {
        headers: { "content-type": "text/event-stream" },
      })) as unknown as typeof fetch;
    const final = await streamEvaluation(
      request,
      () => {},
      undefined,
      fetchImpl,
    );
    expect(final.done).toBe(true);
    expect(final.error).toMatch(/ended before the report/);
    expect(final.pending).toEqual([]);
  });
});
