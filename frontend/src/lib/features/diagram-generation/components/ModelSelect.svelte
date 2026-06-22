<script lang="ts">
  import * as Select from "$lib/components/ui/select/index.js";
  import { Label } from "$lib/components/ui/label";

  import { modelGroups, models } from "../data/models";

  let { value = $bindable("gemma-3-4b") }: { value: string } = $props();

  const selectedLabel = $derived(
    models.find((model) => model.value === value)?.label ?? "Select model",
  );
</script>

<div class="grid gap-3">
  <Label class="font-bold" for="model">Model</Label>

  <Select.Root type="single" name="model" bind:value>
    <Select.Trigger id="model" class="w-[180px]">
      {selectedLabel}
    </Select.Trigger>

    <Select.Content>
      {#each modelGroups as group}
        <Select.Group>
          <Select.Label>{group}</Select.Label>
          {#each models.filter((model) => model.group === group) as model}
            <Select.Item value={model.value} label={model.label}>
              {model.label.replace(`${group} `, "")}
            </Select.Item>
          {/each}
        </Select.Group>
      {/each}
    </Select.Content>
  </Select.Root>
</div>
