<script lang="ts">
  /**
   * @component
   * Displays a single step of the agentic diagram generation process,
   * handling different step types including thinking, tool calls, tool results, and final output.
   *
   * @prop {GenerationStep} step - The generation step data to render.
   */
  import type { GenerationStep, ToolResult } from "../types";
  import {
    formatObject,
    formatParameterValue,
    isToolCallContent,
    getToolResultCallId,
    isToolResultContent,
  } from "../utils/generation-stream";

  let { step }: { step: GenerationStep } = $props();

  /**
   * Determines the human-readable status label for a tool result.
   * @param result - The tool result object.
   * @returns A string label such as "Passed", "Success", or "Failed".
   */
  function getResultStatusLabel(result: ToolResult) {
    if (!result.success) return "Failed";
    return result.name === "syntax_check" ? "Passed" : "Success";
  }

  /**
   * Returns the Tailwind CSS classes for the tool result status badge.
   * @param result - The tool result object.
   * @returns A string of CSS classes.
   */
  function getResultStatusClass(result: ToolResult) {
    return result.success
      ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300"
      : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300";
  }
</script>

{#snippet metadataField(label: string, value: string)}
  <div class="grid min-w-0 gap-1 text-xs text-muted-foreground">
    <span class="font-semibold uppercase tracking-wider">{label}</span>
    <div class="break-all font-mono">{value}</div>
  </div>
{/snippet}

<div class="grid min-w-0 gap-3 text-card-foreground">
  {#if step.type === "tool_result" && isToolResultContent(step.content)}
    <div class="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-start gap-3">
      {@render metadataField(
        "Time",
        new Date(step.timestamp).toLocaleTimeString(),
      )}
      <span
        class={`rounded-md px-2 py-1 text-xs font-medium ${getResultStatusClass(step.content)}`}
      >
        {getResultStatusLabel(step.content)}
      </span>
    </div>
  {:else}
    {@render metadataField(
      "Time",
      new Date(step.timestamp).toLocaleTimeString(),
    )}
  {/if}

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
    <div class="grid min-w-0 gap-3">
      {@render metadataField("Call ID", step.content.id)}

      <div class="grid min-w-0 gap-2">
        <div
          class="text-xs font-semibold text-muted-foreground uppercase tracking-wider"
        >
          Parameters
        </div>
        {#each Object.entries(step.content.parameters) as [key, value]}
          <div class="grid min-w-0 gap-1 rounded-md border bg-muted/50 p-3">
            <div
              class="break-words font-mono text-xs font-semibold text-foreground"
            >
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
    <div class="grid min-w-0 gap-3">
      {@render metadataField("Call ID", getToolResultCallId(step.content))}

      <div class="grid min-w-0 gap-2">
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
