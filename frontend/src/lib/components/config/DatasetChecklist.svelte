<script lang="ts">
  import { Checkbox } from "$lib/components/ui/checkbox/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import type { DatasetInfo } from "$lib/api/schema";
  import { datasetTitle, toggleDataset } from "$lib/datasets";

  /** Dataset multiselect; `null` means "all datasets", `[]` means "none". */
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
  /** Explicit empty selection (`[]`); `null`/`undefined` means "all". */
  const noneSelected = $derived(value != null && value.length === 0);

  function toggle(dataset: string, checked: boolean) {
    onchange(toggleDataset(value, allNames, dataset, checked));
  }
</script>

<!-- Two rows on purpose: label + bulk actions, then the checkboxes. Keeps
     the block compact next to other form inputs and shift-free when the
     selection changes (no row appears or disappears). -->
<div class="grid gap-1.5">
  <div class="flex items-center justify-between gap-2">
    <span class="text-xs font-medium text-muted-foreground">Datasets</span>
    <div class="flex gap-1">
      <Button
        variant="ghost"
        size="xs"
        disabled={disabled || allSelected}
        onclick={() => onchange(null)}
      >
        Select all
      </Button>
      <Button
        variant="ghost"
        size="xs"
        disabled={disabled || noneSelected}
        onclick={() => onchange([])}
      >
        Deselect all
      </Button>
    </div>
  </div>
  <div class="flex flex-wrap items-center gap-x-4 gap-y-1.5">
    {#each datasets as dataset (dataset.name)}
      <div class="flex items-center gap-1.5">
        <Checkbox
          id="{id}-{dataset.name}"
          checked={!value || value.includes(dataset.name)}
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
</div>
