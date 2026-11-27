/**
 * Parser for the PlantUML component-diagram subset used by CompoGen (datasets and generated output):
 *
 *   [Component] -- Interface_I      component provides the interface (lollipop)
 *   [Component] --( Interface_I     component requires the interface (socket)
 *   Interface_I -- [Component]      provides (reversed)
 *   Interface_I )-- [Component]     requires (reversed)
 *   [A] --> [B]  /  [A] ..> [B]     direct component dependency
 *   component "Long name" as C      declarations (also `component C`, `interface I`, `() "I" as X`)
 *
 * Unknown lines are collected in `unparsed` instead of failing, so the Graph view still shows what it
 * understood. The result is the `{components, interfaces, provides, requires}` structure PLAN M6d asks the
 * backend for; until the backend exposes it the frontend parses client-side.
 */

export type ParsedDiagram = {
  components: { id: string; label: string }[];
  interfaces: { id: string; label: string }[];
  /** [componentId, interfaceId] */
  provides: [string, string][];
  /** [componentId, interfaceId] */
  requires: [string, string][];
  /** [fromComponentId, toComponentId] */
  dependencies: [string, string][];
  unparsed: { line: number; text: string }[];
  hasStart: boolean;
  hasEnd: boolean;
};

const COMPONENT_REF = String.raw`\[([^\]]+)\]`;
const NAME_REF = String.raw`("[^"]+"|[A-Za-z_][\w.]*)`;
const ARROW = String.raw`\s*([-.]+(?:\(|>)?|\)?[-.]+|<[-.]+)\s*`;

const RE_DECL_COMPONENT = new RegExp(
  String.raw`^component\s+${NAME_REF}(?:\s+as\s+([\w.]+))?\s*$|^component\s+${COMPONENT_REF}(?:\s+as\s+([\w.]+))?\s*$`,
  "i",
);
const RE_DECL_INTERFACE = new RegExp(
  String.raw`^(?:interface|\(\))\s+${NAME_REF}(?:\s+as\s+([\w.]+))?\s*$`,
  "i",
);
const RE_RELATION = new RegExp(
  String.raw`^(${COMPONENT_REF}|${NAME_REF})${ARROW}(${COMPONENT_REF}|${NAME_REF})\s*(?::.*)?$`,
);

const IGNORED = [
  /^'/, // comment
  /^skinparam\b/i,
  /^(title|left to right direction|top to bottom direction|hide|show|scale)\b/i,
  /^(package|node|folder|frame|cloud|rectangle|database)\b.*\{\s*$/i,
  /^\}\s*$/,
  /^note\b/i,
  /^end\s?note\b/i,
];

function unquote(name: string): string {
  return name.replace(/^"|"$/g, "").trim();
}

export function parsePlantUml(source: string): ParsedDiagram {
  const components = new Map<string, string>();
  const interfaces = new Map<string, string>();
  const aliases = new Map<
    string,
    { kind: "component" | "interface"; id: string }
  >();
  const provides = new Map<string, [string, string]>();
  const requires = new Map<string, [string, string]>();
  const dependencies = new Map<string, [string, string]>();
  const unparsed: ParsedDiagram["unparsed"] = [];
  let hasStart = false;
  let hasEnd = false;

  const addComponent = (label: string) => {
    const id = `c:${label}`;
    if (!components.has(id)) components.set(id, label);
    return id;
  };
  const addInterface = (label: string) => {
    const id = `i:${label}`;
    if (!interfaces.has(id)) interfaces.set(id, label);
    return id;
  };
  /** Resolves an endpoint: `[X]` is a component, an alias is what it was declared as, else an interface. */
  const endpoint = (bracket: string | undefined, name: string | undefined) => {
    if (bracket !== undefined) {
      const label = bracket.trim();
      const alias = aliases.get(label);
      if (alias) return alias;
      return { kind: "component" as const, id: addComponent(label) };
    }
    const label = unquote(name ?? "");
    const alias = aliases.get(label);
    if (alias) return alias;
    if (components.has(`c:${label}`))
      return { kind: "component" as const, id: `c:${label}` };
    return { kind: "interface" as const, id: addInterface(label) };
  };

  const lines = source.split(/\r?\n/);
  lines.forEach((raw, index) => {
    // Some dataset files have "@enduml@startuml" on one line.
    for (const text of raw.split(/(?=@startuml)|(?<=@enduml)/)) {
      const line = text.trim();
      if (!line) continue;
      if (/^@startuml/i.test(line)) {
        hasStart = true;
        continue;
      }
      if (/^@enduml/i.test(line)) {
        hasEnd = true;
        continue;
      }
      if (/^```/.test(line) || IGNORED.some((re) => re.test(line))) continue;

      let m = RE_DECL_COMPONENT.exec(line);
      if (m) {
        const label = unquote(m[1] ?? m[3] ?? "");
        const id = addComponent(label);
        const alias = m[2] ?? m[4];
        if (alias) aliases.set(alias, { kind: "component", id });
        continue;
      }
      m = RE_DECL_INTERFACE.exec(line);
      if (m) {
        const id = addInterface(unquote(m[1]));
        if (m[2]) aliases.set(m[2], { kind: "interface", id });
        continue;
      }
      m = RE_RELATION.exec(line);
      if (m) {
        // groups: 1 left, 2 left-bracket, 3 left-name, 4 arrow, 5 right, 6 right-bracket, 7 right-name
        const left = endpoint(m[2], m[3]);
        const arrow = m[4];
        const right = endpoint(m[6], m[7]);
        const socketRight = arrow.endsWith("(");
        const socketLeft = arrow.startsWith(")");
        if (left.kind === "component" && right.kind === "interface") {
          const key = `${left.id}|${right.id}`;
          if (socketRight || arrow.endsWith(">"))
            requires.set(key, [left.id, right.id]);
          else provides.set(key, [left.id, right.id]);
        } else if (left.kind === "interface" && right.kind === "component") {
          const key = `${right.id}|${left.id}`;
          if (socketLeft || arrow.startsWith("<"))
            requires.set(key, [right.id, left.id]);
          else provides.set(key, [right.id, left.id]);
        } else if (left.kind === "component" && right.kind === "component") {
          const [from, to] = arrow.startsWith("<")
            ? [right.id, left.id]
            : [left.id, right.id];
          dependencies.set(`${from}|${to}`, [from, to]);
        } else {
          unparsed.push({ line: index + 1, text: line });
        }
        continue;
      }
      unparsed.push({ line: index + 1, text: line });
    }
  });

  return {
    components: [...components].map(([id, label]) => ({ id, label })),
    interfaces: [...interfaces].map(([id, label]) => ({ id, label })),
    provides: [...provides.values()],
    requires: [...requires.values()],
    dependencies: [...dependencies.values()],
    unparsed,
    hasStart,
    hasEnd,
  };
}

/** Component names of a diagram (used by the mock search/evaluation). */
export function diagramTerms(parsed: ParsedDiagram): string[] {
  return [
    ...parsed.components.map((c) => c.label),
    ...parsed.interfaces.map((i) => i.label),
  ];
}

/** Extracts the PlantUML block from model output (fenced code or @startuml…@enduml). */
export function extractPlantUml(text: string): string {
  const fenced = text.match(/```(?:plantuml|puml)?\s*([\s\S]*?)```/i);
  if (fenced?.[1]?.includes("@startuml")) return fenced[1].trim();
  const block = text.match(/@startuml[\s\S]*?@enduml/);
  if (block) return block[0].trim();
  return fenced?.[1]?.trim() ?? text.trim();
}
