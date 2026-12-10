<script lang="ts">
  import * as Select from "$lib/components/ui/select/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import ShuffleIcon from "@lucide/svelte/icons/shuffle";
  import { randomItem } from "$lib/api/client";
  import type { DatasetInfo, ItemDetail } from "$lib/api/schema";
  import { toast } from "svelte-sonner";
  import { datasetTitle } from "$lib/datasets";

  /** Random demo specification from a chosen dataset or from a random one. */
  let {
    datasets,
    onpick,
    label = "Random example",
  }: {
    datasets: DatasetInfo[];
    onpick: (item: ItemDetail) => void;
    label?: string;
  } = $props();

  let dataset = $state("__any");
  let busy = $state(false);

  async function pick() {
    busy = true;
    try {
      onpick(
        await randomItem(datasets, dataset === "__any" ? undefined : dataset),
      );
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      busy = false;
    }
  }
</script>

<div class="flex items-center gap-1">
  <Select.Root type="single" bind:value={dataset}>
    <!-- w-24 below sm: at 280px (Fold cover) the demo row (select + separator
         + icon button + items combobox) has only ~256px of min-content budget;
         w-28 pushed it 19px past the viewport. -->
    <Select.Trigger
      class="h-8 w-24 sm:w-28 @4xl/toolbar:w-36"
      aria-label="Dataset for the random example"
    >
      <span class="truncate">
        {dataset === "__any" ? "Any dataset" : datasetTitle(dataset)}
      </span>
    </Select.Trigger>
    <Select.Content>
      <Select.Item value="__any" label="Any dataset">Any dataset</Select.Item>
      {#each datasets as d (d.name)}
        <Select.Item value={d.name} label={datasetTitle(d.name)}
          >{datasetTitle(d.name)} ({d.items.length})</Select.Item
        >
      {/each}
    </Select.Content>
  </Select.Root>
  <Button
    variant="outline"
    disabled={busy}
    onclick={pick}
    title={label}
    aria-label={label}
  >
    <ShuffleIcon class="size-4" />
    <!-- R2-b: the label follows the toolbar's width (the settings panel
         narrows it), not the viewport; the tooltip keeps the name. -->
    <span class="hidden @4xl/toolbar:inline">{label}</span>
  </Button>
</div>
