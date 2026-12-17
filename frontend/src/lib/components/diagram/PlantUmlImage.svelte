<script lang="ts">
  import { browser } from "$app/environment";
  import { onDestroy, untrack } from "svelte";
  import { SvelteMap } from "svelte/reactivity";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import ZoomInIcon from "@lucide/svelte/icons/zoom-in";
  import ZoomOutIcon from "@lucide/svelte/icons/zoom-out";
  import MaximizeIcon from "@lucide/svelte/icons/maximize";
  import DownloadIcon from "@lucide/svelte/icons/download";

  let {
    source,
    filename,
    onUseGraph,
  }: {
    source: string;
    /** Preferred download name (without extension); falls back to the
     * @startuml line's token, then "diagram". */
    filename?: string;
    onUseGraph?: () => void;
  } = $props();

  /** Pan/zoom of the rendered image (panzoom scale + translation). */
  type ImageViewport = { scale: number; x: number; y: number };

  /** One cached render. `blobUrl` is session-local (recreated from `svg` after a reload). */
  type RenderEntry = {
    svg: string;
    error: string;
    viewport?: ImageViewport;
    blobUrl?: string;
  };

  /**
   * Render cache at module scope, so switching pages does not re-render
   * through the PlantUML server and the pan/zoom position survives. Persisted
   * to sessionStorage as SVG text (blob URLs do not survive a reload), bounded
   * LRU — oldest entries dropped first. Blob URLs are never revoked: the cap
   * bounds the memory and the browser frees them on unload.
   */
  const CACHE_KEY = "compogen.diagram.render.v1";
  const MAX_CACHE = 3;
  const renderCache = new SvelteMap<string, RenderEntry>();

  function blobUrlFor(entry: RenderEntry): string {
    if (!entry.blobUrl) {
      entry.blobUrl = URL.createObjectURL(
        new Blob([entry.svg], { type: "image/svg+xml" }),
      );
    }
    return entry.blobUrl;
  }

  /** Download name: the explicit prop, then the @startuml line's token, then
   * "diagram" — sanitized so any diagram title survives as a file name. */
  function downloadName(): string {
    const raw =
      filename?.trim() ||
      source.match(/@startuml\s+([^\r\n]+)/)?.[1]?.trim() ||
      "diagram";
    const safe = raw
      .replace(/[^\w.-]+/g, "-")
      .replace(/-{2,}/g, "-")
      .replace(/^[-.]+|[-.]+$/g, "");
    return `${safe || "diagram"}.svg`;
  }

  /** Save the rendered SVG — the same bytes the viewer shows — to disk. */
  async function download() {
    const entry = renderCache.get(source);
    const text =
      entry === undefined ? await fetch(url).then((r) => r.text()) : entry.svg;
    const href = URL.createObjectURL(
      new Blob([text], { type: "image/svg+xml" }),
    );
    const a = document.createElement("a");
    a.href = href;
    a.download = downloadName();
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  }

  function persistRenderCache() {
    if (!browser) return;
    try {
      const entries = [...renderCache.entries()].map(([source, e]) => ({
        source,
        svg: e.svg,
        error: e.error,
        viewport: e.viewport,
      }));
      sessionStorage.setItem(CACHE_KEY, JSON.stringify(entries));
    } catch {
      /* storage unavailable */
    }
  }

  function rememberRender(text: string, entry: Omit<RenderEntry, "blobUrl">) {
    renderCache.set(text, entry);
    while (renderCache.size > MAX_CACHE) {
      const oldest = renderCache.keys().next().value;
      if (oldest === undefined) break;
      renderCache.delete(oldest);
    }
    persistRenderCache();
  }

  if (browser) {
    try {
      const raw = sessionStorage.getItem(CACHE_KEY);
      if (raw) {
        const entries = JSON.parse(raw) as Array<{
          source: string;
          svg: string;
          error?: string;
          viewport?: ImageViewport;
        }>;
        for (const e of entries) {
          if (typeof e.source === "string" && typeof e.svg === "string") {
            renderCache.set(e.source, {
              svg: e.svg,
              error: e.error ?? "",
              viewport: e.viewport,
            });
          }
        }
      }
    } catch {
      /* corrupt cache */
    }
  }

  let url = $state("");
  let error = $state("");
  let loading = $state(false);
  let host = $state<HTMLDivElement>();
  let panzoom: {
    zoomIn: () => void;
    zoomOut: () => void;
    reset: (options?: {
      startX?: number;
      startY?: number;
      startScale?: number;
    }) => void;
    destroy: () => void;
    zoomWithWheel: (e: WheelEvent) => void;
  } | null = null;
  /** Viewport to apply once the panzoom instance exists (cache hit). */
  let pendingViewport: ImageViewport | null = null;

  function setUrl(next: string) {
    url = next;
  }

  // Debounced render through the BFF (/api/render → plantuml-server); the SVG is shown as an <img>,
  // so scripts embedded in it never run. A cached render is shown immediately instead.
  $effect(() => {
    const text = source;
    if (!text.trim()) {
      setUrl("");
      error = "";
      pendingViewport = null;
      return;
    }
    // untrack: the effect must only react to `source`, not to cache writes.
    const cached = untrack(() => renderCache.get(text));
    if (cached) {
      setUrl(blobUrlFor(cached));
      error = cached.error;
      pendingViewport = cached.viewport ?? null;
      return;
    }
    pendingViewport = null;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      loading = true;
      try {
        const response = await fetch("/api/render", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ source: text }),
          signal: controller.signal,
        });
        // C19: every failure (syntax error, unreachable server, …) comes back as a JSON
        // `{detail}` message — the error image is gone, so there is no svg branch here.
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(
            body.detail ?? `Rendering failed (${response.status}).`,
          );
        }
        const blob = await response.blob();
        setUrl(URL.createObjectURL(blob));
        error = "";
        rememberRender(text, { svg: await blob.text(), error: "" });
      } catch (e) {
        if ((e as Error).name === "AbortError") return;
        setUrl("");
        error = (e as Error).message;
      } finally {
        loading = false;
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  });

  $effect(() => {
    if (!host || !url) return;
    const el = host;
    let disposed = false;
    let onChange: ((e: Event) => void) | null = null;
    import("@panzoom/panzoom").then(({ default: Panzoom }) => {
      if (disposed) return;
      panzoom?.destroy();
      // The saved viewport goes in as the panzoom start transform: the library
      // applies scale synchronously and pan in a deferred task. Restoring
      // manually after init would be clobbered by that deferred pan (and its
      // change events would corrupt the cached viewport).
      const saved = pendingViewport;
      pendingViewport = null;
      const instance = Panzoom(el, {
        maxScale: 8,
        minScale: 0.2,
        canvas: true,
        startX: saved?.x ?? 0,
        startY: saved?.y ?? 0,
        startScale: saved?.scale ?? 1,
      });
      panzoom = instance;
      el.parentElement?.addEventListener("wheel", instance.zoomWithWheel);
      // Track the viewport live: panzoom fires `panzoomchange` (with {x, y,
      // scale}) on every gesture, so the cache entry is always current — no
      // dependence on teardown order when the component is destroyed.
      const entrySource = source;
      onChange = (e: Event) => {
        const d = (e as CustomEvent<{ x: number; y: number; scale: number }>)
          .detail;
        const entry = renderCache.get(entrySource);
        if (entry) entry.viewport = { scale: d.scale, x: d.x, y: d.y };
      };
      el.addEventListener("panzoomchange", onChange);
    });
    return () => {
      disposed = true;
      if (onChange) el.removeEventListener("panzoomchange", onChange);
      if (panzoom) {
        el.parentElement?.removeEventListener("wheel", panzoom.zoomWithWheel);
        panzoom.destroy();
        panzoom = null;
      }
    };
  });

  function onPageHide() {
    // The viewport is tracked live in memory; only the reload needs the flush.
    persistRenderCache();
  }

  // pagehide also fires on a reload, where Svelte's destroy may not run.
  if (browser) window.addEventListener("pagehide", onPageHide);

  // Svelte 5 runs destroy callbacks during server rendering too — the
  // listener was only ever added in the browser, so the removal needs the
  // same guard.
  onDestroy(() => {
    if (browser) window.removeEventListener("pagehide", onPageHide);
  });
</script>

<!-- h-full fills the card; flex-col + the flex-1 wrapper below keep the image
     centered even when the card is content-sized (percentage heights do not
     resolve against a min-height-only parent). -->
<div class="relative flex h-full min-h-64 w-full flex-col overflow-hidden">
  {#if !source.trim()}
    <p class="p-4 text-sm text-muted-foreground">No diagram yet.</p>
  {:else if error && !url}
    <div class="grid gap-3 p-4 text-sm">
      <!-- C19: the message is PlantUML's own report (version, offending line with caret,
           error class): mono + pre-wrap keeps the excerpt and caret aligned. -->
      <p class="whitespace-pre-wrap font-mono text-xs text-muted-foreground">
        {error}
      </p>
      {#if onUseGraph}
        <Button size="sm" variant="outline" class="w-fit" onclick={onUseGraph}
          >Show the graph view</Button
        >
      {/if}
    </div>
  {:else if loading && !url}
    <Skeleton class="m-4 h-48 w-[calc(100%-2rem)]" />
  {:else if url}
    <div class="min-h-0 flex-1 cursor-grab active:cursor-grabbing">
      <div
        bind:this={host}
        class="flex h-full w-full items-center justify-center p-4"
      >
        <!-- R2-c: scaled to fit the card (up or down), not shown at its
             natural size, which left small diagrams tiny in a large card. -->
        <img
          src={url}
          alt="Rendered component diagram"
          class="h-full w-full object-contain dark:invert"
        />
      </div>
    </div>
    <div class="absolute top-2 right-2 flex gap-1">
      <Button
        size="icon"
        variant="outline"
        class="mr-1.5 size-8"
        aria-label="Download diagram as SVG"
        onclick={download}
      >
        <DownloadIcon class="size-4" />
      </Button>
      <Button
        size="icon"
        variant="outline"
        class="size-8"
        aria-label="Zoom in"
        onclick={() => panzoom?.zoomIn()}
      >
        <ZoomInIcon class="size-4" />
      </Button>
      <Button
        size="icon"
        variant="outline"
        class="size-8"
        aria-label="Zoom out"
        onclick={() => panzoom?.zoomOut()}
      >
        <ZoomOutIcon class="size-4" />
      </Button>
      <Button
        size="icon"
        variant="outline"
        class="size-8"
        aria-label="Reset zoom"
        onclick={() =>
          // reset() returns to the panzoom start transform, which is the
          // restored viewport here; reset to the default view explicitly.
          panzoom?.reset({ startX: 0, startY: 0, startScale: 1 })}
      >
        <MaximizeIcon class="size-4" />
      </Button>
    </div>
    {#if error}
      <p
        class="absolute bottom-2 left-2 rounded bg-background/90 px-2 py-1 text-xs text-destructive"
      >
        {error}
      </p>
    {/if}
  {/if}
</div>
