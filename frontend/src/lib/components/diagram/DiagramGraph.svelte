<script lang="ts">
  import "@xyflow/svelte/dist/style.css";
  import { browser } from "$app/environment";
  import { onDestroy, untrack } from "svelte";
  import { SvelteMap } from "svelte/reactivity";
  import {
    SvelteFlow,
    Controls,
    Background,
    MarkerType,
    type Node,
    type Edge,
    type NodeTypes,
    type Viewport,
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

  type Direction = "DOWN" | "RIGHT";
  type Positions = Record<string, { x: number; y: number }>;

  /** One cached graph: layout direction, viewport and dragged node positions per direction. */
  type GraphEntry = {
    horizontal: boolean;
    viewports: Partial<Record<Direction, Viewport>>;
    positions: Partial<Record<Direction, Positions>>;
  };

  /**
   * Graph state cache at module scope, so switching pages (or reloading) does
   * not reset the viewport, the layout direction or dragged nodes. Persisted
   * to sessionStorage (plain JSON), bounded LRU — oldest entries dropped first.
   */
  const CACHE_KEY = "compogen.diagram.graph.v1";
  const MAX_CACHE = 3;
  const graphCache = new SvelteMap<string, GraphEntry>();

  function persistGraphCache() {
    if (!browser) return;
    try {
      sessionStorage.setItem(
        CACHE_KEY,
        JSON.stringify([...graphCache.entries()]),
      );
    } catch {
      /* storage unavailable */
    }
  }

  function ensureEntry(text: string): GraphEntry {
    let entry = graphCache.get(text);
    if (!entry) {
      entry = { horizontal: false, viewports: {}, positions: {} };
      graphCache.set(text, entry);
      while (graphCache.size > MAX_CACHE) {
        const oldest = graphCache.keys().next().value;
        if (oldest === undefined) break;
        graphCache.delete(oldest);
      }
    }
    return entry;
  }

  if (browser) {
    try {
      const raw = sessionStorage.getItem(CACHE_KEY);
      if (raw) {
        const entries = JSON.parse(raw) as Array<[string, GraphEntry]>;
        for (const [text, entry] of entries) {
          if (typeof text === "string" && entry && typeof entry === "object") {
            graphCache.set(text, {
              horizontal: Boolean(entry.horizontal),
              viewports: entry.viewports ?? {},
              positions: entry.positions ?? {},
            });
          }
        }
      }
    } catch {
      /* corrupt cache */
    }
  }

  let nodes = $state.raw<Node[]>([]);
  let edges = $state.raw<Edge[]>([]);
  let error = $state("");
  // One-time init from the cache: the direction is user state from here on.
  let horizontal = $state(
    untrack(() => graphCache.get(source)?.horizontal ?? false),
  );
  let version = $state(0);

  const parsed = $derived(parsePlantUml(source));

  /** Saved viewport of the current direction, if the user panned/zoomed before. */
  function savedViewport(): Viewport | undefined {
    return graphCache.get(source)?.viewports[horizontal ? "RIGHT" : "DOWN"];
  }

  function toggleHorizontal() {
    horizontal = !horizontal;
    ensureEntry(source).horizontal = horizontal;
    persistGraphCache();
  }

  function saveViewport(viewport: Viewport) {
    ensureEntry(source).viewports[horizontal ? "RIGHT" : "DOWN"] = viewport;
    persistGraphCache();
  }

  /** Saves the dragged node positions (tab switch / reload). */
  function capturePositions() {
    ensureEntry(source).positions[horizontal ? "RIGHT" : "DOWN"] =
      Object.fromEntries(
        nodes.map((n) => [n.id, { x: n.position.x, y: n.position.y }]),
      );
    persistGraphCache();
  }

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
        // Keep the user's dragged positions for this direction, if any.
        // untrack: the layout must only react to the source/direction, not to cache writes.
        const saved = untrack(() => graphCache.get(source)?.positions[dir]);
        nodes = layout.nodes.map((n) => ({
          id: n.id,
          type: n.kind === "component" ? "component" : "iface",
          position: saved?.[n.id] ?? { x: n.x, y: n.y },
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

  function onPageHide() {
    capturePositions();
  }

  // pagehide also fires on a reload, where Svelte's destroy may not run.
  if (browser) window.addEventListener("pagehide", onPageHide);

  // Svelte 5 runs destroy callbacks during server rendering too: skip the
  // whole cleanup there — the listener was never added, and capturePositions
  // must not write the module-scoped graph cache on the server (it would be
  // shared across requests).
  onDestroy(() => {
    if (!browser) return;
    capturePositions();
    window.removeEventListener("pagehide", onPageHide);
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
        fitView={!savedViewport()}
        initialViewport={savedViewport()}
        minZoom={0.1}
        maxZoom={2.5}
        forceColorMode={mode.current === "dark" ? "dark" : "light"}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
        onmoveend={(event, viewport) => {
          // Only user gestures carry an event; programmatic moves (fitView) do not.
          if (event) saveViewport(viewport);
        }}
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
      <Button size="sm" variant="outline" onclick={toggleHorizontal}>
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
