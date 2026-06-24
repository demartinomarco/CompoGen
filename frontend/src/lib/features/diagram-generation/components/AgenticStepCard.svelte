<script lang="ts">
  import type { AgenticStep } from "../types";

  import {
    formatObject,
    formatParameterValue,
    isToolCallContent,
    getToolResultCallId,
    isToolResultContent,
  } from "../utils/agentic-output";

  let { step, index }: { step: AgenticStep; index: number } = $props();
</script>

<div class="rounded-lg border bg-card p-4 text-card-foreground shadow-sm">
  <div class="mb-3 flex items-center justify-between gap-3">
    <div class="flex items-center gap-2">
      <span
        class="rounded-md bg-muted px-2 py-1 font-mono text-xs text-muted-foreground"
      >
        {index + 1}
      </span>

      <span class="rounded-md border px-2 py-1 text-xs font-medium capitalize">
        {step.type.replace("_", " ")}
      </span>
    </div>

    <time class="font-mono text-xs text-muted-foreground">
      {new Date(step.timestamp).toLocaleTimeString()}
    </time>
  </div>

  {#if step.type === "thinking"}
    <p class="whitespace-pre-wrap break-words text-sm leading-relaxed">
      {step.content}
    </p>
  {:else if step.type === "output"}
    <pre
      class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{step.content}</pre>
  {:else if step.type === "tool_call" && isToolCallContent(step.content)}
    <div class="grid gap-3">
      <div>
        <div class="text-sm font-semibold">{step.content.name}</div>
        <div class="font-mono text-xs text-muted-foreground">
          {step.content.id}
        </div>
      </div>

      <div class="grid gap-2">
        <div class="text-xs font-semibold text-muted-foreground">
          Parameters
        </div>

        {#each Object.entries(step.content.parameters) as [key, value]}
          <div class="grid gap-1 rounded-md bg-muted p-3">
            <div class="font-mono text-xs font-semibold">{key}</div>

            <pre
              class="max-h-96 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">{formatParameterValue(
                value,
              )}</pre>
          </div>
        {/each}
      </div>
    </div>
  {:else if step.type === "tool_result" && isToolResultContent(step.content)}
    <div class="grid gap-3">
      <div class="flex items-center justify-between gap-3">
        <div>
          <div class="text-sm font-semibold">{step.content.name}</div>
          <div class="font-mono text-xs text-muted-foreground">
            Call ID: {getToolResultCallId(step.content)}
          </div>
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
        <div class="text-xs font-semibold text-muted-foreground">Result</div>

        <pre
          class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{formatObject(
            step.content.response,
          )}</pre>
      </div>
    </div>
  {/if}
</div>
