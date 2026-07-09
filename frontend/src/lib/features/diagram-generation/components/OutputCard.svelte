<script lang="ts">
  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import { tick } from "svelte";
  import type { ChatMessage, GenerationTrace } from "../types";
  import AgenticOutputView from "./AgenticOutputView.svelte";

  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import Terminal from "@lucide/svelte/icons/terminal";
  import BookOpen from "@lucide/svelte/icons/book-open";
  import User from "@lucide/svelte/icons/user";
  import Bot from "@lucide/svelte/icons/bot";

  let {
    agentic,
    messages = [],
    generationTrace,
    generatedDiagram = $bindable(""),
    isGenerating = false,
    generationError = "",
    streamStatus = "Ready",
    maxIterations = 4,
    scrollKey = 0,
  }: {
    agentic: boolean;
    messages: ChatMessage[];
    generationTrace: GenerationTrace | null;
    generatedDiagram: string;
    isGenerating?: boolean;
    generationError?: string;
    streamStatus?: string;
    maxIterations?: number;
    scrollKey?: number;
  } = $props();

  let showReasoning = $state(false);
  let svgOutput = $state("");
  let renderError = $state("");
  let isRenderingSvg = $state(false); // Controls the rendering skeleton state
  let containerEl = $state<HTMLDivElement>();
  let panzoomInstance = $state<any>(null);
  let openTab = $state("code");

  function displayMessageContent(content: string) {
    return content.trimEnd();
  }

  let systemMessages = $derived(messages.filter((m) => m.role === "system"));
  let lastUserIndex = $derived(
    messages.findLastIndex((m) => m.role === "user"),
  );

  let fewShotMessages = $derived(
    messages.filter((m, i) => m.role !== "system" && i < lastUserIndex),
  );

  let finalMessages = $derived(
    messages.filter((m, i) => m.role !== "system" && i >= lastUserIndex),
  );

  let hasTrace = $derived(
    Boolean(
      generationTrace &&
      (generationTrace.output ||
        generationTrace.steps.length > 0 ||
        generationTrace.metadata),
    ),
  );

  let hasProcess = $derived(
    Boolean(generationTrace && generationTrace.steps.length > 0),
  );
  let hasReasoning = $derived(
    Boolean(
      generationTrace &&
      generationTrace.steps.some((step) => step.type === "thinking"),
    ),
  );

  let lastElement = $state<HTMLDivElement>();

  // Handles auto-scrolling down the sequence stack
  $effect(() => {
    if (!isGenerating) return;

    void tick().then(() => {
      lastElement?.scrollIntoView({ behavior: "auto", block: "end" });
    });
  });

  // Reactive endpoint fetch loop to handle both immediate imports and all-at-once streams
  $effect(() => {
    const diagramSnapshot = generatedDiagram;

    if (!diagramSnapshot) {
      svgOutput = "";
      renderError = "";
      return;
    }

    // Set up an AbortController to cleanly abandon older requests if rapid updates happen
    const controller = new AbortController();
    isRenderingSvg = true;

    fetch("/api/diagrams/render", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ source: diagramSnapshot }),
      signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok) {
          const backendError = await res.text();
          throw new Error(
            backendError || `Server error (Status ${res.status})`,
          );
        }
        return res.text();
      })
      .then((svg) => {
        svgOutput = svg;
        renderError = "";
      })
      .catch((err) => {
        if (err.name === "AbortError") return;
        console.error("Diagram engine pipe error:", err);
        svgOutput = "";
        renderError = err.message || "Failed to process diagram canvas.";
      })
      .finally(() => {
        isRenderingSvg = false;
      });

    return () => {
      controller.abort();
    };
  });

  // Client-side effect to dynamically pull and attach interactive Pan & Zoom controls
  $effect(() => {
    // Only bind Panzoom if we aren't loading, have an output, and a visual target container exists
    if (isRenderingSvg || !svgOutput || !containerEl) return;

    const svgElement = containerEl.querySelector("svg");
    if (!svgElement) return;

    let isDestroyed = false;
    let handleWheel: (e: WheelEvent) => void;

    import("@panzoom/panzoom")
      .then((mod) => {
        const Panzoom = mod.default || mod;

        if (isDestroyed || !containerEl) return;

        if (panzoomInstance) {
          panzoomInstance.destroy();
          panzoomInstance = null;
        }

        // Force structural isolation layout rules so raw SVG properties don't blow up card widths
        svgElement.style.position = "absolute";
        svgElement.style.left = "0";
        svgElement.style.top = "0";
        svgElement.style.width = "auto";
        svgElement.style.height = "auto";
        svgElement.style.maxWidth = "none";
        svgElement.style.maxHeight = "none";
        svgElement.style.transformOrigin = "0 0";

        panzoomInstance = Panzoom(svgElement, {
          maxScale: 5,
          minScale: 0.01,
          contain: false,
          canvas: false,
          step: 0.1,
        });

        // Trigger safe initial centering alignment configuration loop
        void tick().then(() => {
          panzoomInstance.reset();
        });

        handleWheel = (e: WheelEvent) => {
          e.preventDefault();
          panzoomInstance.zoomWithWheel(e);
        };

        containerEl.addEventListener("wheel", handleWheel, { passive: false });
      })
      .catch((err) => {
        console.error("Panzoom lifecycle initialize failure:", err);
      });

    return () => {
      isDestroyed = true;
      if (panzoomInstance) {
        panzoomInstance.destroy();
        panzoomInstance = null;
      }
      if (handleWheel && containerEl) {
        containerEl.removeEventListener("wheel", handleWheel);
      }
    };
  });

  function openDiagramInNewTab() {
    if (!svgOutput) return;

    const blob = new Blob([svgOutput], {
      type: "image/svg+xml;charset=utf-8",
    });

    const url = URL.createObjectURL(blob);
    window.open(url, "_blank", "noopener,noreferrer");

    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
</script>

{#snippet chatBubble(msg: ChatMessage)}
  <div class="flex w-full {msg.role === 'user' ? 'justify-end' : ''}">
    <div
      class="{msg.role === 'user'
        ? 'max-w-[92%] bg-primary text-primary-foreground md:max-w-[85%]'
        : 'min-w-0 text-card-foreground'} whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm shadow-sm md:px-5 md:py-4"
    >
      <div
        class="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider {msg.role ===
        'user'
          ? 'opacity-70'
          : 'text-muted-foreground'}"
      >
        {#if msg.role === "user"}
          <User class="h-3.5 w-3.5" /> User
        {:else}
          <Bot class="h-3.5 w-3.5" /> Assistant
        {/if}
      </div>
      <div class="leading-relaxed break-words">
        {displayMessageContent(msg.content)}
      </div>
    </div>
  </div>
{/snippet}

<div class="relative flex flex-col gap-6 w-full min-w-0">
  {#if generationError}
    <div
      class="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm font-medium text-destructive"
    >
      {generationError}
    </div>
  {/if}

  {#if isGenerating && messages.length === 0}
    <div class="grid gap-3 rounded-xl border bg-card p-4">
      <div
        class="flex items-center gap-2 text-sm font-medium text-muted-foreground"
      >
        <LoaderCircle class="h-4 w-4 animate-spin text-primary" />
        Waiting for sent prompt...
      </div>
      <Skeleton class="h-4 w-2/3" />
      <Skeleton class="h-4 w-5/6" />
      <Skeleton class="h-4 w-1/2" />
    </div>
  {/if}

  {#if systemMessages.length > 0}
    <Accordion.Root type="single" class="w-full">
      <Accordion.Item
        value="system-prompts"
        class="rounded-xl border bg-muted/40 px-4"
      >
        <Accordion.Trigger class="py-4 hover:no-underline">
          <div
            class="flex items-center gap-3 text-sm font-semibold text-muted-foreground"
          >
            <Terminal class="h-4 w-4" />
            <span>View System Instructions ({systemMessages.length})</span>
          </div>
        </Accordion.Trigger>
        <Accordion.Content class="flex flex-col gap-4 pb-5 pt-2 border-t mt-2">
          {#each systemMessages as msg}
            <div
              class="flex w-full flex-col gap-2 rounded-lg bg-background p-4 border shadow-sm"
            >
              <span
                class="text-xs font-bold uppercase tracking-widest text-muted-foreground"
                >System Prompt</span
              >
              <div
                class="whitespace-pre-wrap font-mono text-xs leading-relaxed text-foreground/80"
              >
                {msg.content}
              </div>
            </div>
          {/each}
        </Accordion.Content>
      </Accordion.Item>
    </Accordion.Root>
  {/if}

  {#if fewShotMessages.length > 0}
    <Accordion.Root type="single" class="w-full">
      <Accordion.Item
        value="few-shot"
        class="rounded-xl border bg-background/50 px-4"
      >
        <Accordion.Trigger class="py-4 hover:no-underline">
          <div
            class="flex items-center gap-3 text-sm font-semibold text-muted-foreground"
          >
            <BookOpen class="h-4 w-4" />
            <span
              >View Few-Shot Examples ({Math.floor(fewShotMessages.length / 2)} pairs)</span
            >
          </div>
        </Accordion.Trigger>
        <Accordion.Content class="flex flex-col gap-5 pb-5 pt-2 border-t mt-2">
          <div class="text-xs text-muted-foreground mb-2">
            These examples were provided to the model to steer its formatting.
          </div>
          {#each fewShotMessages as msg}
            {@render chatBubble(msg)}
          {/each}
        </Accordion.Content>
      </Accordion.Item>
    </Accordion.Root>
  {/if}

  {#each finalMessages as msg}
    {@render chatBubble(msg)}
  {/each}

  {#if generationTrace && (hasTrace || isGenerating)}
    <div class="mt-2 flex w-full flex-col gap-5 text-card-foreground min-w-0">
      <div
        class="flex min-w-0 items-center justify-between gap-2 border-b pb-4"
      >
        <div
          class="flex min-w-0 flex-1 items-center gap-2 text-xs font-bold uppercase tracking-wider text-primary"
        >
          {#if isGenerating}
            <LoaderCircle class="h-4 w-4 animate-spin" />
          {:else}
            <Bot class="h-4 w-4" />
          {/if}
          <span class="min-w-0 truncate">{streamStatus}</span>
        </div>

        <div class="flex shrink-0 items-center justify-end gap-2">
          {#if generationTrace.outputBestEffort}
            <span
              class="rounded-md bg-amber-100 px-2 py-1 text-xs font-medium text-amber-900 dark:bg-amber-950 dark:text-amber-200"
            >
              Best effort
            </span>
          {/if}

          {#if hasReasoning || (agentic && hasProcess)}
            <Button
              variant="outline"
              size="sm"
              class="h-8 shrink-0 text-xs font-semibold"
              onclick={() => (showReasoning = !showReasoning)}
            >
              {showReasoning ? "Hide Process" : "View Process"}
            </Button>
          {/if}
        </div>
      </div>

      {#if generationTrace.outputBestEffort}
        <div
          class="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200"
        >
          Best-effort diagram extraction was used{generationTrace.outputSource
            ? ` (${generationTrace.outputSource})`
            : ""}.
        </div>
      {/if}

      {#if showReasoning || (isGenerating && !generationTrace.output && (hasReasoning || agentic))}
        <div
          class="min-w-0 overflow-hidden rounded-xl border bg-muted/20 p-3 md:p-4"
        >
          <AgenticOutputView
            trace={generationTrace}
            {isGenerating}
            maxToolIterations={agentic ? maxIterations : 0}
          />
        </div>
      {/if}

      <!-- Interactive Diagram Tab Workplace -->
      <div class="grid gap-3 pt-2 w-full min-w-0">
        <Tabs.Root bind:value={openTab} class="w-full min-w-0">
          <div
            class="flex items-center justify-between gap-3 border-b pb-2 mb-4"
          >
            <Tabs.List class="grid grid-cols-2 w-[220px]">
              <Tabs.Trigger value="visualizer">Visualizer</Tabs.Trigger>
              <Tabs.Trigger value="code">Code</Tabs.Trigger>
            </Tabs.List>

            {#if generationTrace.duration !== undefined}
              <span class="font-mono text-xs text-muted-foreground">
                {generationTrace.duration} ms
              </span>
            {/if}
          </div>

          <!-- Tab Content Viewport: Interactive Diagram Canvas -->
          <Tabs.Content
            value="visualizer"
            class="mt-0 focus-visible:outline-none focus-visible:ring-0 w-full min-w-0 overflow-hidden"
          >
            {#if isGenerating && !generatedDiagram}
              <div
                class="grid gap-2 rounded-xl border bg-background p-3 h-96 items-center justify-center"
              >
                <div
                  class="flex flex-col items-center gap-2 text-muted-foreground"
                >
                  <LoaderCircle class="h-5 w-5 animate-spin text-primary" />
                  <span class="text-xs font-medium"
                    >Generating visual asset...</span
                  >
                </div>
              </div>
            {:else if renderError}
              <div
                class="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-xs font-mono text-destructive h-96 overflow-auto"
              >
                <p class="font-bold mb-1">Rendering Pipeline Exception:</p>
                {renderError}
              </div>
            {:else if svgOutput || isRenderingSvg}
              <!-- Main Visual Canvas Container (Preserves Form Factor / Fullscreen View modes) -->
              <div
                class="relative border bg-slate-50 dark:bg-zinc-950/20 overflow-hidden select-none touch-none group transition-all duration-200 shadow-inner rounded-xl h-[400px] md:h-[480px]"
              >
                <!-- Explicit UI Action Overlays (Floating Control HUD) -->
                <div
                  class="absolute bottom-3 right-3 z-20 flex gap-1 bg-background/90 backdrop-blur-sm p-1 rounded-lg border shadow-sm opacity-60 hover:opacity-100 transition-opacity"
                >
                  <Button
                    variant="ghost"
                    size="icon"
                    class="h-8 w-8"
                    onclick={() => panzoomInstance?.zoomIn()}
                    disabled={isRenderingSvg && !svgOutput}
                    title="Zoom In"
                  >
                    <svg
                      xmlns="http://www.w3.org/2000/svg"
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      ><line x1="12" y1="5" x2="12" y2="19"></line><line
                        x1="5"
                        y1="12"
                        x2="19"
                        y2="12"
                      ></line></svg
                    >
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    class="h-8 w-8"
                    onclick={() => panzoomInstance?.zoomOut()}
                    disabled={isRenderingSvg && !svgOutput}
                    title="Zoom Out"
                  >
                    <svg
                      xmlns="http://www.w3.org/2000/svg"
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      ><line x1="5" y1="12" x2="19" y2="12"></line></svg
                    >
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    class="h-8 w-8"
                    onclick={() => {
                      panzoomInstance?.reset();
                      void tick().then(() => {
                        panzoomInstance?.center();
                      });
                    }}
                    disabled={isRenderingSvg && !svgOutput}
                    title="Reset Layout Position"
                  >
                    <svg
                      xmlns="http://www.w3.org/2000/svg"
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      ><path
                        d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"
                      ></path><polyline points="3 3 3 8 8 8"></polyline></svg
                    >
                  </Button>

                  <!-- New Tab -->
                  <Button
                    variant="ghost"
                    size="icon"
                    class="h-8 w-8 border-l pl-1 rounded-none rounded-r-md"
                    onclick={openDiagramInNewTab}
                    disabled={isRenderingSvg && !svgOutput}
                    title="Open diagram in new tab"
                  >
                    <svg
                      xmlns="http://www.w3.org/2000/svg"
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    >
                      <path d="M15 3h6v6" />
                      <path d="M10 14L21 3" />
                      <path
                        d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"
                      />
                    </svg>
                  </Button>
                </div>

                <!-- Inline Rendering States -->
                {#if isRenderingSvg && !svgOutput}
                  <!-- Content skeleton placeholder frames matching the UI boundary dimensions -->
                  <div
                    class="w-full h-full flex flex-col p-6 space-y-4 justify-center animate-pulse bg-background/40"
                  >
                    <Skeleton class="h-6 w-[200px] rounded" />
                    <Skeleton class="h-32 w-full rounded-lg" />
                    <Skeleton class="h-4 w-[340px] rounded" />
                  </div>
                {:else}
                  <!-- Interactive Drag and Zoom Window Box Container -->
                  <div
                    bind:this={containerEl}
                    class="relative w-full h-full cursor-grab active:cursor-grabbing overflow-hidden"
                  >
                    <!-- Inner wrapper tracking raw SVG inputs. Keeps layout clean and eliminates structural gaps -->
                    <div
                      class="relative w-full h-full flex items-center justify-center transition-all duration-150 [&_svg]:block"
                      class:opacity-40={isRenderingSvg}
                    >
                      {@html svgOutput}
                    </div>
                  </div>
                {/if}
              </div>
            {:else}
              <div
                class="flex items-center justify-center h-96 border border-dashed rounded-xl bg-card/50 text-xs text-muted-foreground"
              >
                No canvas content available. Generate a prompt stream log to
                render diagram markup.
              </div>
            {/if}
          </Tabs.Content>

          <!-- Tab Content Viewport: Plain Code Representation -->
          <Tabs.Content
            value="code"
            class="mt-0 focus-visible:outline-none focus-visible:ring-0 w-full min-w-0"
          >
            {#if isGenerating && !generatedDiagram}
              <div class="grid gap-2 rounded-xl border bg-background p-3">
                <Skeleton class="h-4 w-3/4" />
                <Skeleton class="h-4 w-5/6" />
                <Skeleton class="h-4 w-2/3" />
                <Skeleton class="h-4 w-1/2" />
              </div>
            {:else}
              <Textarea
                id="generated-diagram"
                bind:value={generatedDiagram}
                class="h-96 min-h-64 max-h-[50dvh] resize-y overflow-auto whitespace-pre bg-background font-mono text-xs leading-relaxed md:h-80 md:min-h-40 md:text-sm"
                placeholder="The generated diagram will appear here."
                wrap="off"
              />
            {/if}
          </Tabs.Content>
        </Tabs.Root>
      </div>
    </div>
  {:else if !isGenerating && !generationError}
    <div
      class="rounded-xl border border-dashed bg-card/50 p-8 text-center text-sm text-muted-foreground"
    >
      Generate a diagram or import a stream log to visualize the prompt, tool
      calls, and output here.
    </div>
  {/if}

  <div
    bind:this={lastElement}
    class="pointer-events-none absolute bottom-0 h-px w-px"
    aria-hidden="true"
  ></div>
</div>
