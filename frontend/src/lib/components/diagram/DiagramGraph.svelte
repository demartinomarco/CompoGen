<script lang="ts">
  import "@xyflow/svelte/dist/style.css";
  import { browser } from "$app/environment";
  import {
    SvelteFlow,
    Controls,
    Background,
    MarkerType,
    type Node,
    type Edge,
    type NodeTypes,
  } from "@xyflow/svelte";
  import { mode } from "mode-watcher";
  import { parsePlantUml } from "$lib/plantuml/parse";
  import { layoutDiagram } from "$lib/plantuml/layout";
  import ComponentNode from "./ComponentNode.svelte";
  import InterfaceNode from "./InterfaceNode.svelte";
  import { Button } from "$lib/components/ui/button/index.js";

  let { source }: { source: string } = $props();

  const nodeTypes: NodeTypes = {
    component: ComponentNode,
    iface: InterfaceNode,
  };

  let nodes = $state.raw<Node[]>([]);
  let edges = $state.raw<Edge[]>([]);
  let error = $state("");
  let horizontal = $state(false);
  let version = $state(0);

  const parsed = $derived(parsePlantUml(source));

  $effect(() => {
    const current = parsed;
    const dir = horizontal ? "RIGHT" : "DOWN";
    if (!browser) return;
    let cancelled = false;
    error = "";
    layoutDiagram(current, dir)
      .then((layout) => {
        if (cancelled) return;
        const provided = new Set(current.provides.map(([, i]) => i));
        const required = new Set(current.requires.map(([, i]) => i));
        nodes = layout.nodes.map((n) => ({
          id: n.id,
          type: n.kind === "component" ? "component" : "iface",
          position: { x: n.x, y: n.y },
          width: n.width,
          height: n.height,
          data: {
            label: n.label,
            horizontal,
            provided: provided.has(n.id),
            required: required.has(n.id),
          },
          draggable: true,
          connectable: false,
        }));
        edges = layout.edges.map((e) => ({
          id: e.id,
          source: e.source,
          target: e.target,
          type: "default",
          animated: false,
          style:
            e.kind === "requires"
              ? "stroke-dasharray: 5 4;"
              : e.kind === "depends"
                ? "stroke-dasharray: 2 3;"
                : "",
          markerEnd:
            e.kind === "provides"
              ? undefined
              : { type: MarkerType.ArrowClosed, width: 16, height: 16 },
        }));
        version++;
      })
      .catch((e: Error) => {
        if (!cancelled) error = e.message || "Layout failed.";
      });
    return () => {
      cancelled = true;
    };
  });
</script>

<div class="relative h-full min-h-64 w-full">
  {#if !source.trim()}
    <p class="p-4 text-sm text-muted-foreground">No diagram yet.</p>
  {:else if error}
    <p class="p-4 text-sm text-destructive">{error}</p>
  {:else if parsed.components.length === 0}
    <p class="p-4 text-sm text-muted-foreground">
      No components recognized. The Graph view understands the component subset
      (<code>[A] -- I</code>, <code>[A] --( I</code>, <code>[A] --> [B]</code>).
    </p>
  {:else if browser}
    {#key version}
      <SvelteFlow
        bind:nodes
        bind:edges
        {nodeTypes}
        fitView
        minZoom={0.1}
        maxZoom={2.5}
        forceColorMode={mode.current === "dark" ? "dark" : "light"}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
      >
        <Controls showLock={false} />
        <Background gap={20} />
      </SvelteFlow>
    {/key}
    <div class="absolute top-2 right-2 z-10 flex items-center gap-2">
      {#if parsed.unparsed.length}
        <span
          class="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-900 dark:bg-amber-950 dark:text-amber-200"
          title={parsed.unparsed.map((u) => `${u.line}: ${u.text}`).join("\n")}
        >
          {parsed.unparsed.length} line(s) not shown
        </span>
      {/if}
      <Button
        size="sm"
        variant="outline"
        onclick={() => (horizontal = !horizontal)}
      >
        {horizontal ? "Top-down" : "Left-right"}
      </Button>
    </div>
    <div
      class="pointer-events-none absolute bottom-2 left-14 z-10 hidden gap-3 rounded bg-background/80 px-2 py-1 text-[10px] text-muted-foreground sm:flex"
    >
      <span>── provides</span><span>- - → requires</span><span>○ interface</span
      >
      <!-- C2: the dashed red circle marks an interface nobody provides (an unresolved dependency). -->
      <span class="flex items-center gap-1">
        <span
          class="inline-block size-3 shrink-0 rounded-full border-2 border-dashed border-destructive"
          aria-hidden="true"
        ></span>
        unprovided interface
      </span>
    </div>
  {/if}
</div>
