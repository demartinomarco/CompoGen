<script lang="ts">
  /**
   * @component
   * A dropdown selector for choosing an LLM model, supporting grouped options and loading states.
   *
   * @prop {string} [value] - The currently selected model value, bindable.
   * @prop {ModelOption[]} [models] - A list of available model options to display.
   * @prop {boolean} [isLoading] - Indicates if the model list is being fetched.
   */
  import * as Select from "$lib/components/ui/select/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Skeleton } from "$lib/components/ui/skeleton";

  import type { ModelOption } from "../types";

  let {
    value = $bindable(""),
    models = [],
    isLoading = false,
  }: {
    value: string;
    models?: ModelOption[];
    isLoading?: boolean;
  } = $props();

  const groups = $derived([...new Set(models.map((model) => model.group))]);
  const selectedLabel = $derived(
    models.find((model) => model.value === value)?.label ?? "Select model",
  );
</script>

<div class="grid gap-3">
  <Label class="font-bold" for="model">Model</Label>

  {#if isLoading}
    <Skeleton class="h-8 w-48" />
  {:else}
    <Select.Root
      type="single"
      name="model"
      bind:value
      disabled={models.length === 0}
    >
      <Select.Trigger id="model" class="w-min-[200px]">
        {selectedLabel}
      </Select.Trigger>

      <Select.Content>
        {#each groups as group}
          <Select.Group>
            <Select.Label>{group}</Select.Label>
            {#each models.filter((model) => model.group === group) as model}
              <Select.Item value={model.value} label={model.label}>
                {model.label}
              </Select.Item>
            {/each}
          </Select.Group>
        {/each}
      </Select.Content>
    </Select.Root>
  {/if}
</div>
