<script lang="ts">
  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea";
  import type { AgenticTrace, ChatMessage } from "../types";
  import AgenticOutputView from "./AgenticOutputView.svelte";

  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import Terminal from "@lucide/svelte/icons/terminal";
  import BookOpen from "@lucide/svelte/icons/book-open";
  import User from "@lucide/svelte/icons/user";
  import Bot from "@lucide/svelte/icons/bot";

  let {
    agentic,
    messages = [],
    agenticOutput,
    generatedDiagram = $bindable(""),
    isGenerating = false,
    generationError = "",
  }: {
    agentic: boolean;
    messages: ChatMessage[];
    agenticOutput: AgenticTrace | null;
    generatedDiagram: string;
    isGenerating?: boolean;
    generationError?: string;
  } = $props();

  let showReasoning = $state(false);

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

  let lastElement = $state<HTMLDivElement>();
  $effect(() => {
    // Reacts to messages, agenticOutput, and isGenerating
    if (messages || agenticOutput || !isGenerating) {
      lastElement?.scrollIntoView({ behavior: "smooth" });
    }
  });
</script>

{#snippet chatBubble(msg: ChatMessage)}
  <div
    class="flex w-full {msg.role === 'user' ? 'justify-end' : 'justify-start'}"
  >
    <div
      class="max-w-[85%] whitespace-pre-wrap rounded-2xl px-5 py-4 text-sm shadow-sm
        {msg.role === 'user'
        ? 'bg-primary text-primary-foreground'
        : 'bg-card border text-card-foreground'}"
    >
      <div
        class="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider opacity-70"
      >
        {#if msg.role === "user"}
          <User class="h-3.5 w-3.5" /> User
        {:else}
          <Bot class="h-3.5 w-3.5" /> Assistant
        {/if}
      </div>
      <div class="leading-relaxed">
        {msg.content}
      </div>
    </div>
  </div>
{/snippet}

<div class="flex flex-col gap-6">
  {#if generationError}
    <div
      class="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm font-medium text-destructive"
    >
      {generationError}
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

  {#if agenticOutput}
    <div bind:this={lastElement} class="flex w-full justify-start mt-2">
      <div
        class="flex w-full max-w-[85%] flex-col gap-5 rounded-2xl border bg-card p-6 text-card-foreground shadow-sm"
      >
        <div class="flex items-center justify-between border-b pb-4">
          <div
            class="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-primary"
          >
            <Bot class="h-4 w-4" /> Final Assistant Output
          </div>
          {#if agentic && agenticOutput.steps.some((s) => s.type !== "output")}
            <Button
              variant="outline"
              size="sm"
              class="h-8 text-xs font-semibold"
              onclick={() => (showReasoning = !showReasoning)}
            >
              {showReasoning ? "Hide Process" : "View Process"}
            </Button>
          {/if}
        </div>

        {#if showReasoning}
          <div class="rounded-xl border bg-muted/20 p-4">
            <AgenticOutputView trace={agenticOutput} />
          </div>
        {/if}

        <div class="grid gap-3 pt-2">
          <span
            class="text-xs font-semibold text-muted-foreground uppercase tracking-widest"
            >Generated diagram</span
          >

          <Textarea
            id="generated-diagram"
            bind:value={generatedDiagram}
            class="min-h-40 h-96 max-h-[500px] overflow-y-auto field-sizing-content bg-background font-mono text-sm leading-relaxed"
            placeholder="The generated diagram will appear here."
          />
        </div>
      </div>
    </div>
  {/if}

  {#if isGenerating}
    <div bind:this={lastElement} class="flex w-full justify-start mt-2">
      <div
        class="flex items-center gap-3 rounded-2xl border bg-card px-5 py-4 text-sm font-medium text-muted-foreground shadow-sm"
      >
        <LoaderCircle class="h-4 w-4 animate-spin text-primary" />
        Processing generation...
      </div>
    </div>
  {/if}
</div>
