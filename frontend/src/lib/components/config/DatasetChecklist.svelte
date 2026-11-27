<script lang="ts">
  import { Checkbox } from "$lib/components/ui/checkbox/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import type { DatasetInfo } from "$lib/api/schema";
  import { datasetTitle } from "$lib/datasets";

  /** Dataset multiselect; `null` means "all datasets". */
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

  function toggle(dataset: string, checked: boolean) {
    const current = value ?? datasets.map((d) => d.name);
    const next = checked
      ? [...new Set([...current, dataset])]
      : current.filter((d) => d !== dataset);
    onchange(
      next.length === datasets.length || next.length === 0 ? null : next,
    );
  }
</script>

<div class="flex flex-wrap gap-x-4 gap-y-1.5">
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
