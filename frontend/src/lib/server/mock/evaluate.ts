/**
 * Mock evaluation: plausible metric results computed from the parsed diagram (syntax, heuristics) and
 * from term overlap (stand-ins for embeddings, judges and graph similarity). Values are NOT the real
 * metrics; the report shape follows `EvaluationReport` / `MetricResult`.
 */
import type {
  EvaluationReport,
  EvaluationRequest,
  HeuristicValue,
  MetricId,
  MetricResult,
} from "$lib/api/schema";
import { parsePlantUml, type ParsedDiagram } from "$lib/plantuml/parse";
import { items, metricsCatalog } from "./data";
import { jaccard, pseudoEmbeddingSimilarity, round, termSet } from "./text";

const THRESHOLDS: Partial<Record<MetricId, number>> = {
  codebleu: 0.517,
  embedding_spec: 0.62,
  embedding_reference: 0.7,
  graph_similarity: 0.483,
};

/** Rough expert medians (mock) for context in the heuristics table. */
const EXPERT_MEDIANS: Record<string, number> = {
  num_components: 8,
  num_interfaces: 9,
  num_connectors: 19,
  fan_out_mean: 1.4,
  density: 0.12,
  modularity: 0.38,
  cyclic_component_ratio: 0,
  unresolved_dependency_ratio: 0,
  unused_interface_ratio: 0,
  orphan_components: 0,
  propagation_cost: 0.22,
};

const DIRECTIONS: Record<string, HeuristicValue["direction"]> = {
  num_components: "neutral",
  num_interfaces: "neutral",
  num_connectors: "neutral",
  fan_out_mean: "lower_better",
  density: "neutral",
  modularity: "higher_better",
  cyclic_component_ratio: "lower_better",
  unresolved_dependency_ratio: "lower_better",
  unused_interface_ratio: "lower_better",
  orphan_components: "lower_better",
  propagation_cost: "lower_better",
};

export function heuristics(parsed: ParsedDiagram): HeuristicValue[] {
  const comps = parsed.components.map((c) => c.id);
  const providers = new Map<string, string[]>();
  for (const [c, i] of parsed.provides)
    providers.set(i, [...(providers.get(i) ?? []), c]);
  // component dependency graph: requirer -> provider
  const deps = new Map<string, Set<string>>(comps.map((c) => [c, new Set()]));
  for (const [c, i] of parsed.requires)
    for (const p of providers.get(i) ?? []) if (p !== c) deps.get(c)?.add(p);
  for (const [a, b] of parsed.dependencies) deps.get(a)?.add(b);

  const n = comps.length;
  const edges = [...deps.values()].reduce((s, d) => s + d.size, 0);
  const required = new Set(parsed.requires.map(([, i]) => i));
  const provided = new Set(parsed.provides.map(([, i]) => i));
  const connected = new Set([
    ...parsed.requires.map(([c]) => c),
    ...parsed.provides.map(([c]) => c),
    ...parsed.dependencies.flat(),
  ]);

  // reachability for propagation cost and cycles
  const reach = new Map<string, Set<string>>();
  for (const c of comps) {
    const seen = new Set<string>();
    const stack = [...(deps.get(c) ?? [])];
    while (stack.length) {
      const x = stack.pop()!;
      if (seen.has(x)) continue;
      seen.add(x);
      stack.push(...(deps.get(x) ?? []));
    }
    reach.set(c, seen);
  }
  const cyclic = comps.filter((c) => reach.get(c)?.has(c)).length;
  const reachTotal = comps.reduce((s, c) => s + (reach.get(c)?.size ?? 0), 0);

  const values: Record<string, number | null> = {
    num_components: n,
    num_interfaces: parsed.interfaces.length,
    num_connectors:
      parsed.provides.length +
      parsed.requires.length +
      parsed.dependencies.length,
    fan_out_mean: n ? round(edges / n) : null,
    density: n > 1 ? round(edges / (n * (n - 1))) : null,
    modularity: n
      ? round(Math.max(0, 0.6 - edges / Math.max(1, n * 2.5)))
      : null,
    cyclic_component_ratio: n ? round(cyclic / n) : null,
    unresolved_dependency_ratio: required.size
      ? round(
          [...required].filter((i) => !provided.has(i)).length / required.size,
        )
      : 0,
    unused_interface_ratio: provided.size
      ? round(
          [...provided].filter((i) => !required.has(i)).length / provided.size,
        )
      : 0,
    orphan_components: comps.filter((c) => !connected.has(c)).length,
    propagation_cost: n ? round(reachTotal / (n * n)) : null,
  };
  return metricsCatalog.default_heuristics.map((name) => ({
    name,
    value: values[name] ?? null,
    direction: DIRECTIONS[name] ?? "neutral",
    expert_median: EXPERT_MEDIANS[name] ?? null,
  }));
}

function referenceText(request: EvaluationRequest): string | null {
  const ref = request.reference;
  if (!ref) return null;
  if (ref.text) return ref.text;
  if (ref.item_id) {
    const item = items.find((i) => i.item_id === ref.item_id);
    const diagram =
      item?.diagrams.find((d) => d.diagram_id === ref.diagram_id) ??
      item?.diagrams[0];
    return diagram?.content ?? null;
  }
  return null;
}

function names(parsed: ParsedDiagram): Set<string> {
  return termSet(
    [...parsed.components, ...parsed.interfaces].map((x) => x.label).join(" "),
  );
}

export function evaluateMetric(
  metric: MetricId,
  request: EvaluationRequest,
): MetricResult {
  const info = metricsCatalog.metrics.find((m) => m.id === metric)!;
  const candidate = parsePlantUml(request.candidate);
  const refText = referenceText(request);
  const spec = request.specification ?? "";
  const base: MetricResult = {
    metric,
    family: info.family,
    mode: info.mode,
    status: "ok",
    raw_value: null,
    threshold: THRESHOLDS[metric] ?? null,
    decision: null,
    pi: null,
    calibration_id: null,
    calibration_backend: null,
    provisional: info.provisional ?? false,
    model: null,
    heuristics: null,
    details: {},
    error: null,
  };
  if (info.needs_reference && !refText) {
    return { ...base, status: "skipped", error: "No reference diagram." };
  }
  if (
    !spec &&
    (metric === "embedding_spec" || metric.startsWith("llm_judge"))
  ) {
    return { ...base, status: "skipped", error: "No specification." };
  }
  const withDecision = (raw: number): MetricResult => {
    const decision = base.threshold != null ? raw >= base.threshold : null;
    return {
      ...base,
      raw_value: round(raw),
      decision,
      pi:
        decision == null
          ? null
          : round(decision ? 0.62 + raw * 0.3 : 0.18 + raw * 0.2),
      calibration_id: base.threshold != null ? "mock-calibration" : null,
      calibration_backend: base.threshold != null ? "llamacpp-gguf" : null,
    };
  };
  switch (metric) {
    case "syntax": {
      const ok =
        candidate.hasStart &&
        candidate.hasEnd &&
        candidate.unparsed.length === 0 &&
        candidate.components.length > 0;
      return {
        ...base,
        raw_value: ok ? 1 : 0,
        decision: ok,
        details: {
          unparsed_lines: candidate.unparsed.map((u) => `${u.line}: ${u.text}`),
          missing_startuml: !candidate.hasStart,
          missing_enduml: !candidate.hasEnd,
        },
      };
    }
    case "heuristics":
      return { ...base, heuristics: heuristics(candidate) };
    case "embedding_spec":
      return {
        ...withDecision(pseudoEmbeddingSimilarity(spec, request.candidate)),
        model:
          request.embedding_model ?? metricsCatalog.embedding_model ?? null,
      };
    case "embedding_reference":
      return {
        ...withDecision(pseudoEmbeddingSimilarity(refText!, request.candidate)),
        model:
          request.embedding_model ?? metricsCatalog.embedding_model ?? null,
      };
    case "codebleu":
      return withDecision(
        0.25 + 0.7 * jaccard(termSet(refText!), termSet(request.candidate)),
      );
    case "graph_similarity": {
      const sim = jaccard(names(parsePlantUml(refText!)), names(candidate));
      return {
        ...withDecision(Math.min(1, 0.2 + sim * 1.1)),
        model:
          request.embedding_model ?? metricsCatalog.embedding_model ?? null,
      };
    }
    case "llm_judge_spec":
    case "llm_judge_reference": {
      const sim =
        metric === "llm_judge_spec"
          ? pseudoEmbeddingSimilarity(spec, request.candidate)
          : pseudoEmbeddingSimilarity(refText!, request.candidate);
      const decision = sim >= 0.6;
      return {
        ...base,
        raw_value: decision ? 1 : 0,
        decision,
        pi: round(decision ? 0.71 : 0.24),
        calibration_id: "icsa2027-llm-judge",
        model: request.judge_model ?? metricsCatalog.judge_model ?? null,
        details: {
          rationale: decision
            ? "The diagram covers the main responsibilities described in the specification."
            : "Several responsibilities of the specification have no matching component.",
        },
      };
    }
  }
}

export function evaluate(request: EvaluationRequest): EvaluationReport {
  const metrics =
    request.metrics ??
    metricsCatalog.metrics.filter((m) => m.in_default_suite).map((m) => m.id);
  return {
    id: `e-${crypto.randomUUID().slice(0, 8)}`,
    created_at: new Date().toISOString(),
    request,
    results: metrics.map((m) => evaluateMetric(m, request)),
    calibration_version: "mock",
    code_version: "mock",
  };
}

/** E2: the report as an SSE stream — `started`, one `metric` per metric (staggered), `report`. */
export function evaluationStream(
  request: EvaluationRequest,
  signal?: AbortSignal,
  delayMs = 250,
): Response {
  const report = evaluate(request);
  const encoder = new TextEncoder();
  let id = 0;
  const frame = (type: string, data: unknown) =>
    encoder.encode(
      `id: ${++id}\nevent: ${type}\ndata: ${JSON.stringify({ type, data })}\n\n`,
    );
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const wait = () => new Promise((r) => setTimeout(r, delayMs));
      try {
        controller.enqueue(
          frame("started", { metrics: report.results.map((r) => r.metric) }),
        );
        // Completion order differs from request order, as in the real service.
        for (const result of [...report.results].reverse()) {
          await wait();
          if (signal?.aborted) return;
          controller.enqueue(frame("metric", result));
        }
        controller.enqueue(frame("report", report));
      } finally {
        try {
          controller.close();
        } catch {
          /* already closed */
        }
      }
    },
  });
  return new Response(stream, {
    headers: {
      "content-type": "text/event-stream",
      "cache-control": "no-cache",
    },
  });
}
