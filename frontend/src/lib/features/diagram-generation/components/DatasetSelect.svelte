<script lang="ts">
  /**
   * @component
   * A select dropdown for choosing a specific dataset item, grouped by category.
   *
   * @prop {string} [value] - The currently selected dataset item value. Bindable.
   * @prop {DatasetItem[]} [items] - The list of available dataset items to choose from.
   * @prop {boolean} [isLoading] - Whether the dataset items are currently loading.
   */
  import * as Select from "$lib/components/ui/select/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Skeleton } from "$lib/components/ui/skeleton";

  import type { DatasetItem } from "../types";

  let {
    value = $bindable(""),
    items = [],
    isLoading = false,
  }: {
    value: string;
    items?: DatasetItem[];
    isLoading?: boolean;
  } = $props();

  /** Unique group names derived from the available dataset items. */
  const groups = $derived([...new Set(items.map((item) => item.group))]);
  
  /** The label of the currently selected dataset item, or a default placeholder. */
  const selectedLabel = $derived(
    items.find((item) => item.value === value)?.label ?? "Select dataset item",
  );
</script>

<div class="grid gap-3">
  <Label class="font-bold" for="dataset-item">Dataset item</Label>

  {#if isLoading}
    <Skeleton class="h-8 w-48" />
  {:else}
    <Select.Root
      type="single"
      name="datasetItem"
      bind:value
      disabled={items.length === 0}
    >
      <Select.Trigger id="dataset-item" class="w-min min-w-48">
        {selectedLabel}
      </Select.Trigger>

      <Select.Content>
        {#each groups as group}
          <Select.Group>
            <Select.Label>{group}</Select.Label>
            {#each items.filter((item) => item.group === group) as item}
              <Select.Item value={item.value} label={item.label}>
                {item.label}
              </Select.Item>
            {/each}
          </Select.Group>
        {/each}
      </Select.Content>
    </Select.Root>
  {/if}
</div>
