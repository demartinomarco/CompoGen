<script lang="ts">
  import { onDestroy } from "svelte";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import ZoomInIcon from "@lucide/svelte/icons/zoom-in";
  import ZoomOutIcon from "@lucide/svelte/icons/zoom-out";
  import MaximizeIcon from "@lucide/svelte/icons/maximize";

  let { source, onUseGraph }: { source: string; onUseGraph?: () => void } =
    $props();

  let url = $state("");
  let error = $state("");
  let loading = $state(false);
  let host = $state<HTMLDivElement>();
  let panzoom: {
    zoomIn: () => void;
    zoomOut: () => void;
    reset: () => void;
    destroy: () => void;
    zoomWithWheel: (e: WheelEvent) => void;
  } | null = null;

  function setUrl(next: string) {
    if (url) URL.revokeObjectURL(url);
    url = next;
  }

  // Debounced render through the BFF (/api/render → plantuml-server); the SVG is shown as an <img>,
  // so scripts embedded in it never run.
  $effect(() => {
    const text = source;
    if (!text.trim()) {
      setUrl("");
      error = "";
      return;
    }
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
        if (
          !response.ok &&
          !(response.headers.get("content-type") ?? "").includes("svg")
        ) {
          const body = await response.json().catch(() => ({}));
          throw new Error(
            body.detail ?? `Rendering failed (${response.status}).`,
          );
        }
        const blob = await response.blob();
        setUrl(URL.createObjectURL(blob));
        error = response.ok
          ? ""
          : "PlantUML reported a syntax error (see the image).";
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
    import("@panzoom/panzoom").then(({ default: Panzoom }) => {
      if (disposed) return;
      panzoom?.destroy();
      const instance = Panzoom(el, {
        maxScale: 8,
        minScale: 0.2,
        canvas: true,
      });
      panzoom = instance;
      el.parentElement?.addEventListener("wheel", instance.zoomWithWheel);
    });
    return () => {
      disposed = true;
      if (panzoom) {
        el.parentElement?.removeEventListener("wheel", panzoom.zoomWithWheel);
        panzoom.destroy();
        panzoom = null;
      }
    };
  });

  onDestroy(() => setUrl(""));
</script>

<div class="relative h-full min-h-64 w-full overflow-hidden">
  {#if !source.trim()}
    <p class="p-4 text-sm text-muted-foreground">No diagram yet.</p>
  {:else if error && !url}
    <div class="grid gap-3 p-4 text-sm">
      <p class="text-muted-foreground">{error}</p>
      {#if onUseGraph}
        <Button size="sm" variant="outline" class="w-fit" onclick={onUseGraph}
          >Show the graph view</Button
        >
      {/if}
    </div>
  {:else if loading && !url}
    <Skeleton class="m-4 h-48 w-[calc(100%-2rem)]" />
  {:else if url}
    <div class="h-full w-full cursor-grab active:cursor-grabbing">
      <div
        bind:this={host}
        class="flex h-full w-full items-center justify-center p-4"
      >
        <img
          src={url}
          alt="Rendered component diagram"
          class="max-h-full max-w-full dark:invert"
        />
      </div>
    </div>
    <div class="absolute top-2 right-2 flex gap-1">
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
        onclick={() => panzoom?.reset()}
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
