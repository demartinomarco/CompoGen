import { describe, expect, it } from "vitest";
import { INTERFACE_SIZE, graphElements } from "./layout";
import { parsePlantUml } from "./parse";

describe("graphElements", () => {
  it("orients edges requirer → interface → provider, plus dependencies", () => {
    const parsed = parsePlantUml(
      "@startuml\n[Web] --( API\n[Server] -- API\n[Web] --> [Server]\n@enduml",
    );
    const { nodes, edges } = graphElements(parsed);
    const kinds = Object.fromEntries(nodes.map((n) => [n.label, n.kind]));
    expect(kinds).toMatchObject({
      Web: "component",
      Server: "component",
      API: "interface",
    });
    const api = nodes.find((n) => n.label === "API")!;
    expect(api.width).toBe(INTERFACE_SIZE);
    const web = nodes.find((n) => n.label === "Web")!;
    const server = nodes.find((n) => n.label === "Server")!;
    expect(edges).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          kind: "requires",
          source: web.id,
          target: api.id,
        }),
        expect.objectContaining({
          kind: "provides",
          source: api.id,
          target: server.id,
        }),
        expect.objectContaining({
          kind: "depends",
          source: web.id,
          target: server.id,
        }),
      ]),
    );
    expect(new Set(edges.map((e) => e.id)).size).toBe(edges.length);
  });

  it("keeps an unprovided interface as a node with only its requires edge (C2)", () => {
    const parsed = parsePlantUml("@startuml\n[Web] --( Missing\n@enduml");
    const { nodes, edges } = graphElements(parsed);
    const missing = nodes.find((n) => n.label === "Missing")!;
    expect(missing.kind).toBe("interface");
    expect(edges.filter((e) => e.kind === "provides")).toEqual([]);
    expect(parsed.provides.some(([, i]) => i === missing.id)).toBe(false);
  });

  it("bounds component widths for very short and very long labels", () => {
    const parsed = parsePlantUml(
      `@startuml\n[A] --> [${"L".repeat(200)}]\n@enduml`,
    );
    const widths = graphElements(parsed).nodes.map((n) => n.width);
    expect(Math.min(...widths)).toBeGreaterThanOrEqual(110);
    expect(Math.max(...widths)).toBeLessThanOrEqual(260);
  });
});
