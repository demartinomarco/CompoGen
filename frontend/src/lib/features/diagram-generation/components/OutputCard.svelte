<script lang="ts">
  /**
   * @component
   * Displays the results of the diagram generation process, including streaming logs,
   * agentic traces, and the final rendered SVG visualization with Pan & Zoom.
   *
   * @prop {boolean} agentic - Whether to enable agentic output views.
   * @prop {ChatMessage[]} [messages=[]] - The conversation history between user and assistant.
   * @prop {GenerationTrace | null} generationTrace - The detailed trace of the generation process.
   * @prop {string} [generatedDiagram=""] - The generated PlantUML code. Bindable.
   * @prop {boolean} [isGenerating=false] - Indicator that a generation process is currently active.
   * @prop {string} [generationError=""] - Error message from the generation process.
   * @prop {string} [streamStatus="Ready"] - Current status of the API stream.
   * @prop {number} [maxIterations=4] - Maximum allowed agent iterations.
   * @prop {number} [scrollKey=0] - Key used to trigger scrolling effects.
   */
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

  /**
   * Sanitizes message content for display by trimming trailing whitespace.
   * @param content - The raw message text content.
   * @returns The trimmed content string.
   */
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

  /**
   * Opens the rendered SVG output in a new browser tab by creating a Blob URL.
   */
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
        value="few-shot-examples"
        class="rounded-xl border bg-muted/40 px-4"
      >
        <Accordion.Trigger class="py-4 hover:no-underline">
          <div
            class="flex items-center gap-3 text-sm font-semibold text-muted-foreground"
          >
            <BookOpen class="h-4 w-4" />
            <span>View Few-Shot Examples ({fewShotMessages.length})</span>
          </div>
        </Accordion.Trigger>
        <Accordion.Content class="flex flex-col gap-4 pb-5 pt-2 border-t mt-2">
          {#each fewShotMessages as msg}
            <div
              class="flex w-full flex-col gap-2 rounded-lg bg-background p-4 border shadow-sm"
            >
              <span
                class="text-xs font-bold uppercase tracking-widest text-muted-foreground"
                >Example</span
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

  {#each finalMessages as msg}
    {@render chatBubble(msg)}
  {/each}

  {#if generationTrace && (hasTrace || isGenerating)}
    <div class="mt-2 flex w-full flex-col gap-5 text-card-foreground min-w-0">
      <div class="flex items-center justify-between px-1">
        <div class="flex items-center gap-2 text-sm font-semibold">
          <Terminal class="h-4 w-4 text-primary" />
          Generation Process
        </div>
        {#if hasReasoning}
          <div class="flex items-center gap-2">
            <span class="text-xs text-muted-foreground">Show Reasoning</span>
            <button
              class="relative h-4 w-8 rounded-full bg-muted transition-colors {showReasoning
                ? 'bg-primary'
                : ''}"
              onclick={() => (showReasoning = !showReasoning)}
            >
              <div
                class="absolute h-3 w-3 rounded-full bg-white transition-all {showReasoning
                  ? 'left-[13px]'
                  : 'left-1'}"
              >
              </div>
            </button>
          </div>
        {/if}
      </div>

      <AgenticOutputView
        {agentic}
        {generationTrace}
        {showReasoning}
      />
    </div>
  {:else if !isGenerating && !generationError}
    <div
      class="mt-2 flex w-full flex-col gap-5 text-card-foreground min-w-0"
    >
      <div class="flex items-center justify-between px-1">
        <div class="flex items-center gap-2 text-sm font-semibold">
          <Bot class="h-4 w-4 text-primary" />
          Final Output
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="h-8 gap-1.5 text-xs"
            onclick={openDiagramInNewTab}
          >
            Open in New Tab
          </Button>
        </div>
      </div>

      <Tabs.Root bind:value={openTab} class="w-full">
        <Tabs.List class="grid w-full grid-cols-2 gap-1 rounded-lg bg-muted p-1">
          <Tabs.Trigger value="code" class="text-xs">PlantUML Code</Tabs.Trigger>
          <Tabs.Trigger value="visual" class="text-xs">Visualization</Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="code" class="mt-2">
          <div class="relative group">
            <Textarea
              readonly
              value={generatedDiagram}
              class="font-mono text-xs min-h-[300px] bg-muted/30 focus-visible:ring-0"
            ></Textarea>
          </div>
        </Tabs.Content>

        <Tabs.Content value="visual" class="mt-2">
          <div class="relative rounded-xl border bg-background overflow-hidden">
            {#if isRenderingSvg}
              <div class="absolute inset-0 flex flex-col items-center justify-center gap-4 p-12">
                <LoaderCircle class="h-8 w-8 animate-spin text-primary/50" />
                <span class="text-xs text-muted-foreground">Rendering diagram...</span>
              </div>
            {:else if renderError}
              <div
                class="flex h-[400px] w-full flex-col items-center justify-center p-6 text-center gap-3"
              >
                <div class="rounded-full bg-destructive/10 p-3 text-destructive">
                  <Terminal class="h-6 w-6" />
                </div>
                <div class="max-w-md">
                  <p class="text-sm font-medium text-foreground">
                    Render Engine Error
                  </p>
                  <p class="text-xs text-muted-foreground mt-1">
                    {renderError}
                  </p>
                </div>
              </div>
            {:else if !svgOutput}
              <div
                class="flex h-[400px] w-full flex-col items-center justify-center p-6 text-center gap-3"
              >
                <div class="rounded-full bg-muted p-3 text-muted-foreground">
                  <Bot class="h-6 w-6" />
                </div>
                <div class="max-w-md">
                  <p class="text-sm font-medium text-foreground">
                    No output available
                  </p>
                  <p class="text-xs text-muted-foreground mt-1">
                    Please start a generation process to see the result.
                  </p>
                </div>
              </div>
            {:else}
              <div
                bind:this={containerEl}
                class="h-[600px] w-full overflow-hidden cursor-grab active:cursor-grabbing"
              >
                {@html svgOutput}
              </div>
            {/if}
          </div>
        </Tabs.Content>
      </Tabs.Root>
    </div>
  {/if}

  <div
    bind:this={lastElement}
    class="h-px w-full"
  ></div>
</div>
