<script lang="ts">
  import { MediaQuery } from "svelte/reactivity";
  import type { Snippet } from "svelte";
  import * as Sheet from "$lib/components/ui/sheet/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import XIcon from "@lucide/svelte/icons/x";

  /**
   * Right-side configuration panel shared by Generate and Evaluate. On large screens it is a column
   * next to the page content; on small screens it becomes a sheet.
   */
  let {
    open = $bindable(false),
    title = "Configuration",
    children,
  }: { open?: boolean; title?: string; children: Snippet } = $props();

  const large = new MediaQuery("min-width: 1024px");
</script>

{#if large.current}
  {#if open}
    <aside
      class="flex w-80 shrink-0 flex-col border-l bg-sidebar xl:w-96"
      aria-label={title}
    >
      <div class="flex h-11 items-center justify-between border-b px-4">
        <h2 class="text-sm font-semibold">{title}</h2>
        <Button
          variant="ghost"
          size="icon"
          class="size-8"
          aria-label="Close configuration"
          onclick={() => (open = false)}
        >
          <XIcon class="size-4" />
        </Button>
      </div>
      <div class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {@render children()}
      </div>
    </aside>
  {/if}
{:else}
  <Sheet.Root bind:open>
    <Sheet.Content side="right" class="w-[92vw] max-w-sm gap-0 p-0">
      <Sheet.Header class="border-b">
        <Sheet.Title>{title}</Sheet.Title>
      </Sheet.Header>
      <div class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {@render children()}
      </div>
    </Sheet.Content>
  </Sheet.Root>
{/if}
