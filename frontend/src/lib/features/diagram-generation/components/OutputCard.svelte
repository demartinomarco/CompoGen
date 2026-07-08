<script lang="ts">
  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton";
  import { Textarea } from "$lib/components/ui/textarea";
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
  $effect(() => {
    const shouldScroll =
      scrollKey > 0 ||
      messages.length > 0 ||
      Boolean(generationTrace) ||
      isGenerating;

    if (!shouldScroll) return;

    void tick().then(() => {
      lastElement?.scrollIntoView({ behavior: "smooth", block: "end" });
    });
  });
</script>

{#snippet chatBubble(msg: ChatMessage)}
  {#if msg.role === "user"}
    <div class="flex w-full justify-end">
      <div
        class="max-w-[92%] whitespace-pre-wrap rounded-2xl bg-primary px-4 py-3 text-sm text-primary-foreground shadow-sm md:max-w-[85%] md:px-5 md:py-4"
      >
        <div
          class="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider opacity-70"
        >
          <User class="h-3.5 w-3.5" /> User
        </div>
        <div class="leading-relaxed">
          {displayMessageContent(msg.content)}
        </div>
      </div>
    </div>
  {:else}
    <div class="min-w-0 text-sm text-card-foreground">
      <div
        class="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground"
      >
        <Bot class="h-3.5 w-3.5" /> Assistant
      </div>
      <div class="whitespace-pre-wrap break-words leading-relaxed">
        {displayMessageContent(msg.content)}
      </div>
    </div>
  {/if}
{/snippet}

<div class="relative flex flex-col gap-6">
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
    <div class="mt-2 flex w-full flex-col gap-5 text-card-foreground">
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

      <div class="grid gap-3 pt-2">
        <div class="flex items-center justify-between gap-3">
          <span
            class="text-xs font-semibold text-muted-foreground uppercase tracking-widest"
            >Generated diagram</span
          >
          {#if generationTrace.duration !== undefined}
            <span class="font-mono text-xs text-muted-foreground">
              {generationTrace.duration} ms
            </span>
          {/if}
        </div>

        {#if isGenerating && !generatedDiagram}
          <div class="grid gap-2 rounded-lg border bg-background p-3">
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
