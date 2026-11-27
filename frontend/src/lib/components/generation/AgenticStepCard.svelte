<script lang="ts">
  import type { TraceStep, ToolResultStep } from "$lib/api/schema";

  let { step }: { step: TraceStep } = $props();

  function formatValue(value: unknown): string {
    if (typeof value === "string") return value.replace(/\\n/g, "\n");
    return JSON.stringify(value, null, 2);
  }

  function resultLabel(result: ToolResultStep) {
    if (!result.success) return "Failed";
    return result.name === "syntax_check" ? "Passed" : "Success";
  }

  function resultClass(result: ToolResultStep) {
    return result.success
      ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300"
      : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300";
  }

  type Hit = { item_id?: string; title?: string; score?: number };
  const searchResults = $derived(
    step.type === "tool_result" && Array.isArray(step.result?.search_results)
      ? (step.result.search_results as Hit[])
      : null,
  );
</script>

{#snippet field(label: string, value: string)}
  <div class="grid min-w-0 gap-1 text-xs text-muted-foreground">
    <span class="font-semibold tracking-wider uppercase">{label}</span>
    <div class="font-mono break-all">{value}</div>
  </div>
{/snippet}

<div class="grid min-w-0 gap-3 text-card-foreground">
  {#if step.timestamp}
    <div class="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-start gap-3">
      {@render field("Time", new Date(step.timestamp).toLocaleTimeString())}
      {#if step.type === "tool_result"}
        <span
          class="rounded-md px-2 py-1 text-xs font-medium {resultClass(step)}"
        >
          {resultLabel(step)}
        </span>
      {/if}
    </div>
  {/if}

  {#if step.type === "thinking"}
    <p
      class="text-sm leading-relaxed break-words whitespace-pre-wrap text-muted-foreground"
    >
      {step.content}
    </p>
  {:else if step.type === "output"}
    <pre
      class="max-h-96 overflow-auto rounded-md border bg-muted/50 p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-muted-foreground">{step.content}</pre>
  {:else if step.type === "tool_call"}
    <div class="grid min-w-0 gap-3">
      {@render field("Call ID", step.id)}
      <div class="grid min-w-0 gap-2">
        <div
          class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
        >
          Arguments
        </div>
        {#each Object.entries(step.arguments ?? {}) as [key, value] (key)}
          <div class="grid min-w-0 gap-1 rounded-md border bg-muted/50 p-3">
            <div
              class="font-mono text-xs font-semibold break-words text-foreground"
            >
              {key}
            </div>
            <pre
              class="max-h-96 overflow-auto font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-muted-foreground">{formatValue(
                value,
              )}</pre>
          </div>
        {/each}
      </div>
    </div>
  {:else if step.type === "tool_result"}
    <div class="grid min-w-0 gap-3">
      {@render field("Call ID", step.call_id)}
      {#if searchResults}
        <div class="grid gap-1">
          <div
            class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
          >
            Search results
          </div>
          <ul class="divide-y rounded-md border text-sm">
            {#each searchResults as hit, i (i)}
              <li class="flex items-center justify-between gap-2 px-3 py-1.5">
                <span class="truncate">{hit.title ?? hit.item_id}</span>
                {#if hit.score != null}
                  <span class="font-mono text-xs text-muted-foreground"
                    >{hit.score}</span
                  >
                {/if}
              </li>
            {/each}
          </ul>
        </div>
      {/if}
      <div class="grid min-w-0 gap-2">
        <div
          class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
        >
          Result
        </div>
        <pre
          class="max-h-96 overflow-auto rounded-md border bg-muted/50 p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-muted-foreground">{formatValue(
            step.result,
          )}</pre>
      </div>
    </div>
  {/if}
</div>
