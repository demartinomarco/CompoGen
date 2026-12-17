<script lang="ts">
  import { Checkbox } from "$lib/components/ui/checkbox/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import type { DatasetInfo } from "$lib/api/schema";
  import { datasetTitle, toggleDataset } from "$lib/datasets";

  /** Dataset multiselect; `null` means "all datasets". An explicit `[]` is a
   * reachable, deliberate state: it selects zero examples, so the form warns
   * and validation disables Generate until a dataset is picked again. */
  let {
    id,
    datasets,
    value,
    onchange,
    disabled = false,
  }: {
    id: string;
    datasets: DatasetInfo[];
    value: string[] | null | undefined;
    onchange: (value: string[] | null) => void;
    disabled?: boolean;
  } = $props();

  const allNames = $derived(datasets.map((d) => d.name));
  const allSelected = $derived(!value || value.length >= allNames.length);
  /** The empty selection — allowed, but it silently yields zero examples, so
   * it warns here and (via the few_shot_requires_dataset violation) disables
   * Generate until the user reselects. */
  const empty = $derived(value != null && value.length === 0);

  /** Which datasets the config selects (`null` = all). */
  function isSelected(name: string): boolean {
    return !value || value.includes(name);
  }

  function checkedMapFromConfig(): Record<string, boolean> {
    const out: Record<string, boolean> = {};
    for (const d of datasets) out[d.name] = isSelected(d.name);
    return out;
  }

  /** The boxes' visual checked state. bits-ui writes a click's new value into
   * the box's own bound state; binding to this map keeps the boxes and the
   * config in lockstep (a plain prop re-pass cannot undo a child's write). */
  const checkedMap = $state<Record<string, boolean>>(checkedMapFromConfig());

  // Re-sync after any config change; a user click writes through the bind
  // without touching `value`, so this cannot loop.
  $effect(() => {
    const next = checkedMapFromConfig();
    for (const d of datasets) checkedMap[d.name] = next[d.name];
  });

  function toggle(dataset: string, checked: boolean) {
    onchange(toggleDataset(value, allNames, dataset, checked));
  }
</script>

<!-- Two rows on purpose: label + bulk actions, then the checkboxes. Keeps
     the block compact next to other form inputs and shift-free when the
     selection changes (no row appears or disappears). -->
<div class="grid gap-1.5">
  <div class="flex items-center justify-between gap-2">
    <!-- Full-ink like every other field label in the workbench; only the
         helper/description lines are muted. -->
    <span class="text-xs font-medium">Datasets</span>
    <div class="flex gap-1">
      <Button
        variant="ghost"
        size="xs"
        disabled={disabled || allSelected}
        onclick={() => onchange(null)}
      >
        Select all
      </Button>
    </div>
  </div>
  <div class="flex flex-wrap items-center gap-x-4 gap-y-1.5">
    {#each datasets as dataset (dataset.name)}
      <div class="flex items-center gap-1.5">
        <Checkbox
          id="{id}-{dataset.name}"
          bind:checked={checkedMap[dataset.name]}
          {disabled}
          onCheckedChange={(c) => toggle(dataset.name, c === true)}
        />
        <Label for="{id}-{dataset.name}" class="text-xs font-normal">
          {datasetTitle(dataset.name)}
          <span class="text-muted-foreground">({dataset.items.length})</span>
        </Label>
      </div>
    {/each}
  </div>
  {#if empty}
    <p class="text-xs text-amber-700 dark:text-amber-400">
      At least one dataset must stay selected.
    </p>
  {/if}
</div>
