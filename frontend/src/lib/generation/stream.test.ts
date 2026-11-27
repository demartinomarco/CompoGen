import { describe, expect, it } from "vitest";
import {
  applyEvent,
  createGenerationState,
  outputRuleLabel,
  SseParser,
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
