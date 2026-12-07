import { beforeAll, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/svelte";
import DiagramGraph from "./DiagramGraph.svelte";

beforeAll(() => {
  // jsdom lacks what the flow canvas measures with.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  globalThis.DOMMatrixReadOnly ??= class {
    m22 = 1;
    constructor() {}
  } as unknown as typeof DOMMatrixReadOnly;
});

const DIAGRAM = `@startuml
[Order Service] -- Order_API_I
[Web Frontend] --( Order_API_I
[Web Frontend] --( Payment_API_I
@enduml`;

describe("DiagramGraph", () => {
  it("asks for a diagram when the source is empty", () => {
    render(DiagramGraph, { props: { source: "  " } });
    expect(screen.getByText("No diagram yet.")).toBeTruthy();
  });

  it("explains the supported subset when nothing parses", () => {
    render(DiagramGraph, { props: { source: "@startuml\nfoo\n@enduml" } });
    expect(screen.getByText(/No components recognized/)).toBeTruthy();
  });

  it("shows the legend, including the unprovided-interface entry (C2)", () => {
    render(DiagramGraph, { props: { source: DIAGRAM } });
    expect(screen.getByText("── provides")).toBeTruthy();
    expect(screen.getByText("- - → requires")).toBeTruthy();
    expect(screen.getByText("unprovided interface")).toBeTruthy();
  });

  it("counts the lines the graph cannot show", () => {
    render(DiagramGraph, {
      props: {
        source: DIAGRAM.replace("@enduml", "this is not plantuml\n@enduml"),
      },
    });
    expect(screen.getByText(/1 line\(s\) not shown/)).toBeTruthy();
  });
});
