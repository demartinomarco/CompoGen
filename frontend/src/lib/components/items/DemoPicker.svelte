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
    <Select.Trigger
      size="sm"
      class="h-8 w-36"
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
    size="sm"
    variant="outline"
    class="h-8 gap-1.5"
    disabled={busy}
    onclick={pick}
  >
    <ShuffleIcon class="size-4" />
    <span class="hidden sm:inline">{label}</span>
  </Button>
</div>
