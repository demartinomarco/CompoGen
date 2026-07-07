<script lang="ts">
  import type { GenerationStep } from "../types";
  import {
    formatObject,
    formatParameterValue,
    isToolCallContent,
    getToolResultCallId,
    isToolResultContent,
  } from "../utils/generation-stream";

  let { step }: { step: GenerationStep } = $props();
</script>

<div class="text-card-foreground">
  {#if step.type === "thinking"}
    <p
      class="whitespace-pre-wrap break-words text-sm leading-relaxed text-muted-foreground"
    >
      {step.content}
    </p>
  {:else if step.type === "output"}
    <pre
      class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/50 p-3 font-mono text-xs leading-relaxed text-muted-foreground">{step.content}</pre>
  {:else if step.type === "tool_call" && isToolCallContent(step.content)}
    <div class="grid gap-3">
      <div>
        <div class="font-mono text-xs text-muted-foreground">
          ID: {step.content.id}
        </div>
      </div>

      <div class="grid gap-2">
        <div
          class="text-xs font-semibold text-muted-foreground uppercase tracking-wider"
        >
          Parameters
        </div>
        {#each Object.entries(step.content.parameters) as [key, value]}
          <div class="grid gap-1 rounded-md border bg-muted/50 p-3">
            <div class="font-mono text-xs font-semibold text-foreground">
              {key}
            </div>
            <pre
              class="max-h-96 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-muted-foreground">{formatParameterValue(
                value,
              )}</pre>
          </div>
        {/each}
      </div>
    </div>
  {:else if step.type === "tool_result" && isToolResultContent(step.content)}
    <div class="grid gap-3">
      <div class="flex items-center justify-between gap-3">
        <div class="font-mono text-xs text-muted-foreground">
          Call ID: {getToolResultCallId(step.content)}
        </div>
        <span
          class={`rounded-md px-2 py-1 text-xs font-medium ${
            step.content.success
              ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300"
              : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300"
          }`}
        >
          {step.content.success ? "Success" : "Failed"}
        </span>
      </div>

      <div class="grid gap-2">
        <div
          class="text-xs font-semibold text-muted-foreground uppercase tracking-wider"
        >
          Result
        </div>
        <pre
          class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/50 p-3 font-mono text-xs leading-relaxed text-muted-foreground">{formatObject(
          step.content.response,
        )}</pre>
      </div>
    </div>
  {/if}
</div>
