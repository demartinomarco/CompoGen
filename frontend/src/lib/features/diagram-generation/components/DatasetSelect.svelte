<script lang="ts">
  import * as Select from "$lib/components/ui/select/index.js";
  import { Label } from "$lib/components/ui/label";

  import { datasetGroups, datasetItems } from "../data/dataset-items";

  let { value = $bindable("") }: { value: string } = $props();

  const selectedLabel = $derived(
    datasetItems.find((item) => item.value === value)?.label ??
      "Select dataset item",
  );
</script>

<div class="grid gap-3">
  <Label class="font-bold" for="dataset-item">Dataset item</Label>

  <Select.Root type="single" name="datasetItem" bind:value>
    <Select.Trigger id="dataset-item" class="w-min">
      {selectedLabel}
    </Select.Trigger>

    <Select.Content>
      {#each datasetGroups as group}
        <Select.Group>
          <Select.Label>{group}</Select.Label>
          {#each datasetItems.filter((item) => item.group === group) as item}
            <Select.Item value={item.value} label={item.label}>
              {item.label}
            </Select.Item>
          {/each}
        </Select.Group>
      {/each}
    </Select.Content>
  </Select.Root>
</div>
