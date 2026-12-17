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
    class: className = "",
  }: {
    datasets: DatasetInfo[];
    onpick: (item: ItemDetail) => void;
    label?: string;
    class?: string;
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

<div class="flex items-center gap-1 {className}">
  <Select.Root type="single" bind:value={dataset}>
    <!-- w-24 below sm: at 280px (Fold cover) the demo row (select + separator
         + icon button + items combobox) has only ~256px of min-content budget;
         w-28 pushed it 19px past the viewport. F6: below sm the row stacks
         full-width, so the select grows (flex-1, min-w-24 floor) and the
         shuffle button carries its label instead of hiding it. The height
         needs `!`: the base's data-[size] height variant (0-2-0) outranks a
         plain max-sm:h-11 (0-1-0) — without it the select stayed 32px next to
         the 44px shuffle button (caught in the 280px shot). -->
    <Select.Trigger
      class="h-8 w-24 sm:w-28 @4xl/toolbar:w-36 max-sm:h-11! max-sm:w-auto max-sm:min-w-24 max-sm:flex-1"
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
    class="max-sm:h-11"
  >
    <ShuffleIcon class="size-4" />
    <!-- R2-b: the label follows the toolbar's width (the settings panel
         narrows it), not the viewport; the tooltip keeps the name. F6: below
         sm there is no hover, so the label is visible instead of hidden. -->
    <span class="hidden @4xl/toolbar:inline max-sm:inline">{label}</span>
  </Button>
</div>
