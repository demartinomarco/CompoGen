<script lang="ts">
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import ShieldCheckIcon from "@lucide/svelte/icons/shield-check";
  import XIcon from "@lucide/svelte/icons/x";

  /** Leak-prevention badge: the source dataset item is excluded from few-shot/RAG/agent search. */
  let {
    itemId,
    title,
    onclear,
  }: { itemId: string; title?: string | null; onclear?: () => void } = $props();
</script>

<span
  class="inline-flex max-w-full items-center gap-1.5 rounded-full border border-emerald-600/30 bg-emerald-50 py-0.5 pr-1 pl-2 text-xs text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200"
>
  <ShieldCheckIcon class="size-3.5 shrink-0" />
  <Tooltip.Root>
    <Tooltip.Trigger class="truncate">
      Source item excluded from examples
    </Tooltip.Trigger>
    <Tooltip.Content class="max-w-72">
      {title ?? itemId} ({itemId}) and all its diagram variants are excluded
      from few-shot, RAG and agentic search results, so the model never sees the
      reference solution.
    </Tooltip.Content>
  </Tooltip.Root>
  {#if onclear}
    <button
      type="button"
      class="rounded-full p-0.5 hover:bg-emerald-200/60 dark:hover:bg-emerald-800/60"
      aria-label="Forget the source item"
      title="Forget the source item (treat the text as free text)"
      onclick={onclear}
    >
      <XIcon class="size-3" />
    </button>
  {/if}
</span>
