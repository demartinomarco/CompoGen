import { describe, expect, it } from "vitest";
import {
  applyEvent,
  createGenerationState,
  failureState,
  outputRuleLabel,
  SseParser,
  streamGeneration,
} from "./stream";
import { safeSnippet } from "$lib/snippet";

const frame = (type: string, data: unknown) =>
  `event: ${type}\ndata: ${JSON.stringify({ type, data })}\n\n`;

describe("SSE stream (M1 wire format)", () => {
  it("parses chunked frames and reduces them to UI state", () => {
    const text =
      frame("status", {
        stage: "resolved",
        message: "Configuration resolved",
        adjustments: [
          {
            kind: "adjustment",
            rule: "few_shot_k_zero",
            field: "x",
            message: "m",
          },
        ],
        excluded_item_ids: ["se2_exams_20200904"],
      }) +
      frame("thinking", { content: "Let me think." }) +
      frame("tool_call", {
        content: {
          id: "c1",
          name: "search_specifications",
          parameters: { q: "x" },
        },
      }) +
      frame("tool_result", {
        content: {
          callId: "c1",
          name: "search_specifications",
          success: true,
          response: [1],
        },
      }) +
      frame("output", {
        content: "```plantuml\n@startuml\n[A] -- I\n@enduml\n```",
        kind: "result",
      }) +
      frame("record", {
        record: {
          id: "g1",
          config: {},
          diagram: "@startuml\n[A] -- I\n@enduml",
          trace: [],
        },
      });
    const parser = new SseParser();
    const events = [
      ...parser.push(text.slice(0, 37)),
      ...parser.push(text.slice(37, 200)),
      ...parser.push(text.slice(200)),
      ...parser.flush(),
    ];
    expect(events.map((e) => e.type)).toEqual([
      "status",
      "thinking",
      "tool_call",
      "tool_result",
      "output",
      "record",
    ]);
    const state = events.reduce(applyEvent, createGenerationState());
    expect(state.excludedItemIds).toEqual(["se2_exams_20200904"]);
    expect(state.adjustments).toHaveLength(1);
    expect(state.steps.map((s) => s.type)).toEqual([
      "thinking",
      "tool_call",
      "tool_result",
    ]);
    expect(state.steps[1]).toMatchObject({ id: "c1", arguments: { q: "x" } });
    expect(state.steps[2]).toMatchObject({
      call_id: "c1",
      result: { value: [1] },
    });
    expect(state.diagram).toBe("@startuml\n[A] -- I\n@enduml");
    expect(state.record?.id).toBe("g1");
    expect(state.done).toBe(true);
  });

  it("terminal error events end the stream with the message", () => {
    const [event] = new SseParser().push(
      frame("error", {
        error_type: "upstream",
        message: "Model failed",
        status_code: 502,
      }),
    );
    const state = applyEvent(createGenerationState(), event);
    expect(state.error).toBe("Model failed");
    expect(state.done).toBe(true);
  });
});

describe("safeSnippet", () => {
  it("keeps only <mark>/<em> highlights", () => {
    expect(
      safeSnippet('a <mark>shop</mark> <script>x</script> &amp; "q"'),
    ).toBe(
      "a <mark>shop</mark> &lt;script&gt;x&lt;/script&gt; &amp; &quot;q&quot;",
    );
    expect(safeSnippet("<em>x</em>")).toBe("<mark>x</mark>");
  });
});

describe("output selection rule (M4)", () => {
  it("is taken from the output_selected status and the record", () => {
    let state = createGenerationState();
    state = applyEvent(state, {
      type: "status",
      data: {
        stage: "output_selected",
        message: "Output selected",
        rule: "last_candidate",
      },
    });
    expect(state.outputRule).toBe("last_candidate");
    expect(outputRuleLabel(state.outputRule)).toContain(
      "last diagram candidate",
    );
    expect(outputRuleLabel("custom")).toBe("custom");
  });
});

describe("run isolation (G9/G10)", () => {
  const encoder = new TextEncoder();
  const request = { specification: "x" } as never;
  const signal = new AbortController().signal;
  const recordFrame = frame("record", {
    record: {
      id: "g1",
      config: {},
      diagram: "@startuml\n[A] -- I\n@enduml",
      trace: [],
    },
  });

  const sseResponse = (chunks: string[]) =>
    new Response(
      new ReadableStream({
        start(c) {
          for (const chunk of chunks) c.enqueue(encoder.encode(chunk));
          c.close();
        },
      }),
      { headers: { "content-type": "text/event-stream" } },
    );

  it("a fetch-level failure after a successful run carries no trace from it", async () => {
    // Run 1 completes with steps and a diagram.
    const box = { state: createGenerationState() };
    await streamGeneration(
      request,
      (s) => (box.state = s),
      signal,
      async () =>
        sseResponse([frame("thinking", { content: "plan" }), recordFrame]),
    );
    expect(box.state.steps.length).toBeGreaterThan(0);
    expect(box.state.diagram).not.toBe("");

    // Run 2: the store resets to a fresh state, then the fetch itself rejects.
    box.state = createGenerationState();
    const error = await streamGeneration(
      request,
      (s) => (box.state = s),
      signal,
      async () => {
        throw new TypeError("Failed to fetch");
      },
    ).catch((e: Error) => e);
    expect(error).toBeInstanceOf(Error);

    // The catch merges onto the fresh state, never onto run 1's.
    const failed = failureState(box.state, (error as Error).message);
    expect(failed.steps).toEqual([]);
    expect(failed.diagram).toBe("");
    expect(failed.record).toBeNull();
    expect(failed.status).toBe("Generation failed");
    expect(failed.done).toBe(true);
  });

  it("a mid-stream failure keeps the partial trace of the current run only", async () => {
    const box = { state: createGenerationState() };
    let reads = 0;
    // Delivers one chunk, then drops the connection on the next read.
    const broken = new ReadableStream({
      pull(c) {
        reads++;
        if (reads === 1)
          c.enqueue(encoder.encode(frame("thinking", { content: "plan" })));
        else c.error(new TypeError("connection reset"));
      },
    });
    const error = await streamGeneration(
      request,
      (s) => (box.state = s),
      signal,
      async () =>
        new Response(broken, {
          headers: { "content-type": "text/event-stream" },
        }),
    ).catch((e: Error) => e);
    expect(error).toBeInstanceOf(Error);

    const failed = failureState(box.state, (error as Error).message);
    expect(failed.steps).toHaveLength(1);
    expect(failed.error).toBe("connection reset");
    expect(failed.diagram).toBe("");
  });
});

describe("delta events (G13)", () => {
  it("accumulate a live preview that the authoritative events clear", () => {
    let s = createGenerationState();
    s = applyEvent(s, {
      type: "delta",
      data: { channel: "thinking", content: "Two " },
    });
    s = applyEvent(s, {
      type: "delta",
      data: { channel: "thinking", content: "parts." },
    });
    s = applyEvent(s, {
      type: "delta",
      data: { channel: "output", content: "```plantuml" },
    });
    expect(s.live).toEqual({ thinking: "Two parts.", output: "```plantuml" });
    expect(s.status).toBe("Writing the diagram");
    expect(s.steps).toEqual([]); // a preview only, not part of the trace

    s = applyEvent(s, { type: "thinking", data: { content: "Two parts." } });
    expect(s.live).toEqual({ thinking: "", output: "```plantuml" });
    expect(s.steps).toHaveLength(1);

    s = applyEvent(s, {
      type: "output",
      data: { content: "```plantuml\n@startuml\n@enduml\n```", final: true },
    });
    expect(s.live).toEqual({ thinking: "", output: "" });
  });

  it("is cleared by an error", () => {
    let s = applyEvent(createGenerationState(), {
      type: "delta",
      data: { channel: "output", content: "x" },
    });
    s = applyEvent(s, { type: "error", data: { message: "boom" } });
    expect(s.live).toEqual({ thinking: "", output: "" });
  });
});
