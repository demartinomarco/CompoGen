<script lang="ts">
  import type {
    MetricsCatalog,
    TraceStep,
    ToolResultStep,
  } from "$lib/api/schema";
  import MetricReport from "$lib/components/evaluation/MetricReport.svelte";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import { safeSnippet } from "$lib/snippet";
  import { toolView } from "$lib/generation/toolResults";

  let {
    step,
    metrics = null,
  }: { step: TraceStep; metrics?: MetricsCatalog | null } = $props();

  /** Structured rendering of MCP tool results by `kind` (M4); null = generic JSON. */
  const view = $derived(
    step.type === "tool_result" ? toolView(step.result, metrics) : null,
  );
  let expanded = $state<number[]>([]);
  function toggle(i: number) {
    expanded = expanded.includes(i)
      ? expanded.filter((x) => x !== i)
      : [...expanded, i];
  }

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
      {#if view?.kind === "search_results"}
        <ul class="divide-y rounded-md border text-sm" data-testid="tool-hits">
          {#each view.hits as hit, i (i)}
            <li class="grid gap-1 px-3 py-1.5">
              <div class="flex items-center justify-between gap-2">
                <span class="truncate font-medium"
                  >{hit.title ?? hit.item_id}</span
                >
                <span class="shrink-0 font-mono text-xs text-muted-foreground"
                  >{hit.dataset ?? ""}{#if hit.score != null}
                    · {hit.score}{/if}</span
                >
              </div>
              {#if hit.snippet}
                <p class="text-xs text-muted-foreground">
                  <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                  {@html safeSnippet(hit.snippet)}
                </p>
              {/if}
              {#if hit.specification || hit.diagram}
                <button
                  type="button"
                  class="justify-self-start text-xs text-primary underline-offset-2 hover:underline"
                  onclick={() => toggle(i)}
                  >{expanded.includes(i) ? "Hide" : "Show"}
                  {hit.specification
                    ? "specification and diagram"
                    : "diagram"}</button
                >
                {#if expanded.includes(i)}
                  {#if hit.specification}
                    <p
                      class="text-xs whitespace-pre-wrap text-muted-foreground"
                    >
                      {hit.specification}
                    </p>
                  {/if}
                  {#if hit.diagram}
                    <DiagramViewer source={hit.diagram} />
                  {/if}
                {/if}
              {/if}
            </li>
          {:else}
            <li class="px-3 py-1.5 text-xs text-muted-foreground">No hits.</li>
          {/each}
        </ul>
      {:else if view?.kind === "evaluation"}
        <MetricReport report={view.report} {metrics} />
        {#if view.ignored.length}
          <ul class="text-xs text-muted-foreground" data-testid="tool-ignored">
            {#each view.ignored as line (line)}<li>Not run · {line}</li>{/each}
          </ul>
        {/if}
      {:else if view?.kind === "metrics"}
        <ul
          class="divide-y rounded-md border text-sm"
          data-testid="tool-metrics"
        >
          {#each view.metrics as m (m.id)}
            <li class="flex items-center justify-between gap-2 px-3 py-1.5">
              <span title={m.description ?? undefined}>{m.name ?? m.id}</span>
              <span class="font-mono text-xs text-muted-foreground"
                >{m.mode ?? ""}{m.needs_reference
                  ? " · needs reference"
                  : ""}</span
              >
            </li>
          {/each}
        </ul>
        {#if view.note}<p class="text-xs text-muted-foreground">
            {view.note}
          </p>{/if}
      {:else}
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
      {/if}
    </div>
  {/if}
</div>
