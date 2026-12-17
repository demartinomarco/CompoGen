/**
 * Layered auto-layout of a parsed component diagram with elkjs (loaded lazily, browser only).
 *
 * Layers run top-down from requirers to providers: `requirer → (socket) interface (lollipop) → provider`.
 * The output is framework-neutral; `DiagramGraph.svelte` maps it to @xyflow/svelte nodes and edges.
 */
import type { ParsedDiagram } from "./parse";

export type LayoutNode = {
  id: string;
  kind: "component" | "interface";
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
};

export type LayoutEdge = {
  id: string;
  source: string;
  target: string;
  kind: "requires" | "provides" | "depends";
};

export const INTERFACE_SIZE = 18;

function componentWidth(label: string): number {
  return Math.max(110, Math.min(260, label.length * 7.5 + 48));
}

export function graphElements(parsed: ParsedDiagram): {
  nodes: Omit<LayoutNode, "x" | "y">[];
  edges: LayoutEdge[];
} {
  const nodes: Omit<LayoutNode, "x" | "y">[] = [
    ...parsed.components.map((c) => ({
      id: c.id,
      kind: "component" as const,
      label: c.label,
      width: componentWidth(c.label),
      height: 44,
    })),
    ...parsed.interfaces.map((i) => ({
      id: i.id,
      kind: "interface" as const,
      label: i.label,
      width: INTERFACE_SIZE,
      height: INTERFACE_SIZE,
    })),
  ];
  const edges: LayoutEdge[] = [
    // requirer (above) → interface
    ...parsed.requires.map(([c, i]) => ({
      id: `r:${c}->${i}`,
      source: c,
      target: i,
      kind: "requires" as const,
    })),
    // interface → provider (below)
    ...parsed.provides.map(([c, i]) => ({
      id: `p:${i}->${c}`,
      source: i,
      target: c,
      kind: "provides" as const,
    })),
    ...parsed.dependencies.map(([a, b]) => ({
      id: `d:${a}->${b}`,
      source: a,
      target: b,
      kind: "depends" as const,
    })),
  ];
  return { nodes, edges };
}

export async function layoutDiagram(
  parsed: ParsedDiagram,
  direction: "DOWN" | "RIGHT" = "DOWN",
): Promise<{ nodes: LayoutNode[]; edges: LayoutEdge[] }> {
  const { nodes, edges } = graphElements(parsed);
  const { default: ELK } = await import("elkjs/lib/elk.bundled.js");
  const elk = new ELK();
  const result = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": direction,
      "elk.layered.spacing.nodeNodeBetweenLayers": "56",
      "elk.spacing.nodeNode": "36",
      "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
      "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
      "elk.separateConnectedComponents": "true",
    },
    children: nodes.map((n) => ({
      id: n.id,
      width: n.width,
      height: n.height,
    })),
    edges: edges.map((e) => ({
      id: e.id,
      sources: [e.source],
      targets: [e.target],
    })),
  });
  const positions = new Map(
    (result.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]),
  );
  return {
    nodes: nodes.map((n) => ({
      ...n,
      ...(positions.get(n.id) ?? { x: 0, y: 0 }),
    })),
    edges,
  };
}
