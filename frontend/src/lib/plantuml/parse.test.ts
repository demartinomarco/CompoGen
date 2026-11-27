import { describe, expect, it } from "vitest";
import items from "$lib/server/mock/fixtures/items.json";
import { extractPlantUml, parsePlantUml } from "./parse";
import { graphElements } from "./layout";

describe("parsePlantUml", () => {
  it("parses the dataset subset (provides / requires)", () => {
    const parsed = parsePlantUml(`@startuml
[Web Client] --( Login_I
[Auth Manager] -- Login_I
[Auth Manager] --( Data_I
[Data Handler] -- Data_I
@enduml`);
    expect(parsed.hasStart && parsed.hasEnd).toBe(true);
    expect(parsed.components.map((c) => c.label)).toEqual([
      "Web Client",
      "Auth Manager",
      "Data Handler",
    ]);
    expect(parsed.interfaces.map((i) => i.label)).toEqual([
      "Login_I",
      "Data_I",
    ]);
    expect(parsed.requires).toEqual([
      ["c:Web Client", "i:Login_I"],
      ["c:Auth Manager", "i:Data_I"],
    ]);
    expect(parsed.provides).toEqual([
      ["c:Auth Manager", "i:Login_I"],
      ["c:Data Handler", "i:Data_I"],
    ]);
    expect(parsed.unparsed).toEqual([]);
  });

  it("handles spacing variants, reversed edges, declarations and dependencies", () => {
    const parsed = parsePlantUml(`@startuml
component "Order Service" as OS
interface Pay_I
[Shop]--( Stream_I
[Player] --(Stream_I
Pay_I -- [Payment]
Pay_I )-- OS
[Shop] --> [Payment]
' a comment
skinparam monochrome true
@enduml`);
    expect(parsed.components.map((c) => c.label)).toEqual([
      "Order Service",
      "Shop",
      "Player",
      "Payment",
    ]);
    expect(parsed.requires).toContainEqual(["c:Order Service", "i:Pay_I"]);
    expect(parsed.requires).toContainEqual(["c:Player", "i:Stream_I"]);
    expect(parsed.provides).toContainEqual(["c:Payment", "i:Pay_I"]);
    expect(parsed.dependencies).toEqual([["c:Shop", "c:Payment"]]);
    expect(parsed.unparsed).toEqual([]);
  });

  it("deduplicates repeated relations and reports unknown lines", () => {
    const parsed = parsePlantUml(
      "@startuml\n[A] --( X_I\n[A] --( X_I\nthis is not plantuml\n@enduml",
    );
    expect(parsed.requires).toHaveLength(1);
    expect(parsed.unparsed).toEqual([
      { line: 4, text: "this is not plantuml" },
    ]);
  });

  it("splits '@enduml@startuml' lines found in some dataset files", () => {
    const parsed = parsePlantUml(
      "@startuml\n[A] -- I\n@enduml@startuml\n[B] --( I\n@enduml",
    );
    expect(parsed.components).toHaveLength(2);
    expect(parsed.unparsed).toEqual([]);
  });

  it("parses every base diagram of the datasets without leftovers", () => {
    for (const item of items) {
      for (const diagram of item.diagrams) {
        const parsed = parsePlantUml(diagram.content);
        expect(
          parsed.unparsed,
          `${item.item_id}/${diagram.diagram_id}`,
        ).toEqual([]);
        expect(parsed.components.length).toBeGreaterThan(0);
      }
    }
  });

  it("builds graph elements: requirer → interface → provider", () => {
    const { nodes, edges } = graphElements(
      parsePlantUml("[A] --( I\n[B] -- I"),
    );
    expect(nodes.map((n) => n.kind)).toEqual([
      "component",
      "component",
      "interface",
    ]);
    expect(edges).toEqual([
      { id: "r:c:A->i:I", source: "c:A", target: "i:I", kind: "requires" },
      { id: "p:i:I->c:B", source: "i:I", target: "c:B", kind: "provides" },
    ]);
  });
});

describe("extractPlantUml", () => {
  it("takes the fenced block or the @startuml block", () => {
    expect(
      extractPlantUml(
        "Here:\n```plantuml\n@startuml\n[A] -- I\n@enduml\n```\nDone",
      ),
    ).toBe("@startuml\n[A] -- I\n@enduml");
    expect(extractPlantUml("text @startuml\n[A] -- I\n@enduml tail")).toBe(
      "@startuml\n[A] -- I\n@enduml",
    );
  });
});
