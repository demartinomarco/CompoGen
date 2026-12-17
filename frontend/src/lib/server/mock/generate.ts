/**
 * Mock generation: builds a plausible component diagram from keywords of the specification and streams
 * it as SSE events following the schema documented in `$lib/generation/stream.ts`.
 */
import type {
  ExampleUsed,
  GenerationRecord,
  GenerationRequest,
  TraceStep,
} from "$lib/api/schema";
import {
  coerceConfig,
  normalizeConfig,
  validateConfig,
  type GenerationConfig,
} from "$lib/config/constraints";
import { capabilities, items, mockState, newId } from "./data";
import { search } from "./search";

const CONCEPTS: [RegExp, string, string][] = [
  [
    /\b(login|log in|authenticat|sign[- ]?in|credential|password)/i,
    "Authentication Manager",
    "Auth_I",
  ],
  [/\b(regist|sign[- ]?up|account)/i, "Account Manager", "Account_I"],
  [/\b(profile|preference)/i, "Profile Manager", "Profile_I"],
  [/\b(search|filter|brows|catalog)/i, "Search Engine", "Search_I"],
  [/\b(recommend|suggest|match)/i, "Recommendation Engine", "Recommendation_I"],
  [
    /\b(notif|alert|email|message|sms)/i,
    "Notification Service",
    "Notification_I",
  ],
  [
    /\b(pay|billing|invoice|purchase|checkout)/i,
    "Payment Gateway",
    "Payment_I",
  ],
  [/\b(order|cart|booking|reservation|request)/i, "Order Manager", "Order_I"],
  [/\b(report|statistic|analytic|dashboard)/i, "Reporting Module", "Report_I"],
  [/\b(map|gps|location|position|route)/i, "Location Service", "Location_I"],
  [/\b(sensor|device|vehicle|car|actuat)/i, "Device Controller", "Device_I"],
  [/\b(image|photo|video|stream|media)/i, "Media Provider", "Media_I"],
  [/\b(schedul|calendar|event|appointment)/i, "Scheduler", "Schedule_I"],
  [/\b(admin|moderat|manage)/i, "Administration Manager", "Admin_I"],
];

export function synthesizeDiagram(spec: string): {
  diagram: string;
  components: string[];
} {
  const found = CONCEPTS.filter(([re]) => re.test(spec)).slice(0, 7);
  const chosen =
    found.length >= 2
      ? found
      : [...found, ...CONCEPTS.slice(0, 3 - found.length)];
  const lines = ["@startuml"];
  for (const [, , iface] of chosen) lines.push(`[Web Client] --( ${iface}`);
  for (const [, component, iface] of chosen) {
    lines.push(`[${component}] -- ${iface}`);
    lines.push(`[${component}] --( Data_Access_I`);
  }
  if (
    chosen.some(([, c]) => c === "Order Manager") &&
    chosen.some(([, c]) => c === "Notification Service")
  )
    lines.push("[Order Manager] --( Notification_I");
  lines.push("[Data Storage] -- Data_Access_I", "@enduml");
  return {
    diagram: lines.join("\n"),
    components: ["Web Client", ...chosen.map(([, c]) => c), "Data Storage"],
  };
}

function examplesFor(
  request: GenerationRequest,
  excluded: string[],
): ExampleUsed[] {
  const p = normalizeConfig(request, capabilities).prompting;
  const examples: ExampleUsed[] = [];
  const candidates = items.filter((i) => !excluded.includes(i.item_id));
  if (p.few_shot.enabled && p.few_shot.k > 0) {
    if (p.few_shot.selection === "random" || !p.rag.enabled) {
      const pool = [...candidates].sort(() => Math.random() - 0.5);
      pool.slice(0, p.few_shot.k).forEach((item, rank) =>
        examples.push({
          item_id: item.item_id,
          diagram_id: "v0_base",
          score: null,
          selector: "random",
          role: "few_shot",
          rank,
          seed: request.decoding?.seed ?? 0,
        }),
      );
    } else {
      const page = search({
        query: request.specification,
        target: "specifications",
        query_type: "text",
        mode: p.rag.mode,
        exclude_item_ids: excluded,
        page: 1,
        page_size: p.few_shot.k,
        with_snippets: false,
        // Mirrors the backend: the effective filter is few_shot.datasets, falling
        // back to rag.datasets (the workbench UI only writes the former).
        datasets: p.few_shot.datasets ?? p.rag.datasets,
      });
      if ("hits" in page)
        page.hits.forEach((hit, rank) =>
          examples.push({
            item_id: hit.item_id,
            diagram_id: "v0_base",
            score: hit.score,
            selector: p.rag.mode,
            role: "few_shot",
            rank,
            seed: null,
          }),
        );
    }
  } else if (p.rag.enabled) {
    const page = search({
      query: request.specification,
      target: "specifications",
      query_type: "text",
      mode: p.rag.mode,
      exclude_item_ids: excluded,
      page: 1,
      page_size: p.rag.k,
      with_snippets: false,
      datasets: p.rag.datasets,
    });
    if ("hits" in page)
      page.hits.forEach((hit, rank) =>
        examples.push({
          item_id: hit.item_id,
          diagram_id: "v0_base",
          score: hit.score,
          selector: p.rag.mode,
          role: "rag",
          rank,
          seed: null,
        }),
      );
  }
  return examples;
}

type Prepared =
  | {
      ok: true;
      resolved: GenerationRequest;
      record: GenerationRecord;
      steps: TraceStep[];
    }
  | { ok: false; status: number; body: unknown };

export function prepareGeneration(request: GenerationRequest): Prepared {
  if (!request.specification?.trim()) {
    return {
      ok: false,
      status: 422,
      body: {
        detail: [
          {
            loc: ["body", "specification"],
            msg: "Field required",
            type: "missing",
          },
        ],
      },
    };
  }
  const base: GenerationConfig = normalizeConfig(request, capabilities);
  const violations = validateConfig(base, capabilities);
  const { config, adjustments } = coerceConfig(base, capabilities);
  // Adjustments that only turn off invalid options are violations on the backend (it does not coerce them).
  const coercionRules = new Set([
    "agentic_excludes_prompting",
    "few_shot_k_zero",
    "few_shot_selection_follows_rag",
  ]);
  if (violations.length) {
    return {
      ok: false,
      status: 422,
      body: {
        detail: "Invalid generation configuration.",
        violations,
        adjustments: adjustments.filter((a) => coercionRules.has(a.rule)),
      },
    };
  }
  const excluded = [
    ...new Set([
      ...(request.source_item_id ? [request.source_item_id] : []),
      ...(request.exclude_item_ids ?? []),
    ]),
  ];
  const resolved: GenerationRequest = {
    ...request,
    ...config,
    exclude_item_ids: excluded,
  };
  const { diagram, components } = synthesizeDiagram(request.specification);
  const now = new Date();
  const ts = (offset: number) => new Date(now.getTime() + offset).toISOString();
  const steps: TraceStep[] = [];
  const cot = config.prompting.cot.enabled;
  const agentic = config.agentic.enabled;
  if (cot || agentic) {
    steps.push({
      type: "thinking",
      content: `The specification describes ${components.length - 2} main responsibilities. I will map each to a component that provides one interface, with a Web Client requiring them and a shared Data Storage.`,
      timestamp: ts(0),
    });
  }
  if (agentic) {
    const query = request.specification.slice(0, 160);
    steps.push({
      type: "tool_call",
      id: "call_1",
      name: "search_specifications",
      arguments: { query, mode: "semantic", k: 3 },
      timestamp: ts(400),
    });
    const page = search({
      query,
      target: "specifications",
      query_type: "text",
      mode: "semantic",
      exclude_item_ids: excluded,
      page: 1,
      page_size: 3,
      with_snippets: true,
      datasets: null,
    });
    steps.push({
      type: "tool_result",
      call_id: "call_1",
      name: "search_specifications",
      success: true,
      result: {
        search_results:
          "hits" in page
            ? page.hits.map((h) => ({
                item_id: h.item_id,
                title: h.title,
                score: h.score,
              }))
            : [],
      },
      timestamp: ts(900),
    });
    steps.push({
      type: "thinking",
      content:
        "Similar systems use a layered decomposition with a single data access interface. I will draft the diagram and check it.",
      timestamp: ts(1100),
    });
    steps.push({
      type: "tool_call",
      id: "call_2",
      name: "evaluate_diagram",
      arguments: { diagram, metrics: ["syntax", "heuristics"] },
      timestamp: ts(1500),
    });
    steps.push({
      type: "tool_result",
      call_id: "call_2",
      name: "evaluate_diagram",
      success: true,
      result: {
        syntax: { valid: true },
        heuristics: {
          num_components: components.length,
          unresolved_dependency_ratio: 0,
        },
      },
      timestamp: ts(2100),
    });
  }
  steps.push({
    type: "output",
    content: "```plantuml\n" + diagram + "\n```",
    timestamp: ts(2500),
  });
  const record: GenerationRecord = {
    id: newId("g"),
    created_at: now.toISOString(),
    config: resolved,
    adjustments,
    rendered_prompt: null,
    examples: examplesFor(resolved, excluded),
    excluded_item_ids: excluded,
    trace: steps,
    diagram,
    raw_output: "```plantuml\n" + diagram + "\n```",
    best_effort: false,
    stop_reason: "stop",
    generation_info: { mock: true, model: request.model.model },
    timings: {
      started_at: now.toISOString(),
      total_ms: 2600,
      time_to_first_token_ms: 350,
    },
    token_usage: {
      input_tokens: Math.round(1200 + request.specification.length / 4),
      output_tokens: 380,
      total_tokens: Math.round(1580 + request.specification.length / 4),
      reasoning_tokens: cot ? 120 : 0,
    },
    code_version: "mock",
    template_hashes: {},
    index_version: "mock-1",
  };
  mockState().records.set(record.id!, record);
  return { ok: true, resolved, record, steps };
}

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(t);
      reject(new DOMException("Aborted", "AbortError"));
    });
  });

export function generationStream(
  prepared: Extract<Prepared, { ok: true }>,
  signal: AbortSignal,
): Response {
  const encoder = new TextEncoder();
  const send = (
    controller: ReadableStreamDefaultController,
    event: string,
    data: unknown,
  ) =>
    controller.enqueue(
      encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`),
    );
  const cancel = new AbortController();
  signal.addEventListener("abort", () => cancel.abort());
  const stream = new ReadableStream({
    async start(controller) {
      // M1 wire format: `event: <type>` + `data: {"type", "data"}`.
      const emit = (type: string, data: unknown) =>
        send(controller, type, { type, data });
      try {
        const { record, steps } = prepared;
        emit("status", {
          stage: "resolved",
          message: "Configuration resolved",
          config: record.config,
          adjustments: record.adjustments,
          excluded_item_ids: record.excluded_item_ids,
        });
        await sleep(150, cancel.signal);
        emit("status", {
          stage: "examples",
          message: record.examples?.length
            ? `${record.examples?.length} example(s) selected`
            : "No examples",
          examples: record.examples,
          excluded_item_ids: record.excluded_item_ids,
        });
        emit("status", { stage: "prompt", message: "Prompt built" });
        emit("status", { stage: "generating", message: "Generating" });
        for (const step of steps) {
          await sleep(450, cancel.signal);
          const timestamp = step.timestamp ?? null;
          // G13: model text is previewed in `delta` chunks before its event, as the service does.
          if (step.type === "thinking" || step.type === "output") {
            const channel = step.type === "thinking" ? "thinking" : "output";
            for (const piece of chunks(step.content, 6)) {
              emit("delta", { channel, content: piece });
              await sleep(120, cancel.signal);
            }
          }
          if (step.type === "thinking") {
            emit("thinking", { content: step.content, timestamp });
          } else if (step.type === "tool_call") {
            emit("tool_call", {
              content: {
                id: step.id,
                name: step.name,
                parameters: step.arguments,
              },
              kind: "intermediate",
              timestamp,
            });
          } else if (step.type === "tool_result") {
            emit("tool_result", {
              content: {
                callId: step.call_id,
                name: step.name,
                success: step.success,
                response: step.result,
              },
              kind: "intermediate",
              timestamp,
            });
          } else {
            emit("output", {
              content: step.content,
              kind: "result",
              best_effort: false,
              timestamp,
            });
          }
        }
        await sleep(200, cancel.signal);
        emit("record", { record });
        controller.close();
      } catch {
        try {
          controller.close();
        } catch {
          /* already closed */
        }
      }
    },
    cancel() {
      cancel.abort();
    },
  });
  return new Response(stream, {
    headers: {
      "content-type": "text/event-stream",
      "cache-control": "no-cache",
    },
  });
}

export function suggestName(spec: string): string {
  const item = items.find((i) => i.specification.trim() === spec.trim());
  const first = (spec.split(/(?<=[.!?])\s/)[0] ?? spec)
    .replace(
      /^(the|this)\s+(system|application|platform|software|project)\s+(is|will be|should be)\s+(an?\s+)?/i,
      "",
    )
    .replace(
      /^(we|you)\s+(want|need|are asked)\s+to\s+(design|build|develop)\s+(an?\s+)?/i,
      "",
    );
  const words = first
    .replace(/[^\w\s-]/g, "")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 6);
  const name = words.join(" ");
  if (!name) return item?.title ?? "Untitled diagram";
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/** Splits a text into `n` roughly equal pieces (mock token streaming). */
function chunks(text: string, n: number): string[] {
  const size = Math.max(1, Math.ceil(text.length / n));
  const out: string[] = [];
  for (let i = 0; i < text.length; i += size) out.push(text.slice(i, i + size));
  return out;
}
