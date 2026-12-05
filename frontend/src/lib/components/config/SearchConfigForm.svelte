<script lang="ts">
  import DatasetChecklist from "./DatasetChecklist.svelte";
  import type { DatasetInfo } from "$lib/api/schema";

  /**
   * Search configuration (S1): the dataset filter, in the side panel like
   * Generate's settings. Mode stays inline with Find/By — it follows the
   * per-search query type rather than the workflow.
   */
  let {
    datasets = [],
    selection = $bindable(),
  }: {
    datasets?: DatasetInfo[];
    /** Dataset filter; `null` = all, `[]` = none. */
    selection: string[] | null;
  } = $props();
</script>

{#if datasets.length}
  <DatasetChecklist
    id="search-cfg-ds"
    {datasets}
    value={selection}
    onchange={(v) => (selection = v)}
  />
{/if}
