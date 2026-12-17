<script lang="ts" module>
  export type ViewerDiagram = { id: string; label: string; content: string };
</script>

<script lang="ts">
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import type { Snippet } from "svelte";

  /**
   * Centered dialog split into specification (left) and diagram (right), with every diagram
   * alternative as a tab and Code/Image/Graph views. Used by Search (dataset items) and Data (saved
   * generations).
   */
  let {
    open = $bindable(false),
    title,
    subtitle,
    specification,
    diagrams,
    selected = $bindable<string | undefined>(undefined),
    loading = false,
    error = "",
    actions,
  }: {
    open?: boolean;
    title: string;
    subtitle?: string;
    specification: string;
    diagrams: ViewerDiagram[];
    selected?: string;
    loading?: boolean;
    error?: string;
    actions?: Snippet;
  } = $props();

  const current = $derived(
    diagrams.find((d) => d.id === selected) ?? diagrams[0],
  );
</script>

<Dialog.Root bind:open>
  <Dialog.Content
    class="flex h-[90dvh] max-h-[90dvh] w-[96vw] max-w-[96vw] flex-col gap-3 p-4 sm:max-w-[96vw] lg:w-[88vw] lg:max-w-[88vw] lg:p-6"
  >
    <Dialog.Header class="pr-8">
      <Dialog.Title class="truncate">{title}</Dialog.Title>
      {#if subtitle}<Dialog.Description>{subtitle}</Dialog.Description>{/if}
    </Dialog.Header>
    {#if error}
      <p class="text-sm text-destructive">{error}</p>
    {:else if loading}
      <div class="grid flex-1 gap-3 md:grid-cols-2">
        <Skeleton class="h-full min-h-40" />
        <Skeleton class="h-full min-h-40" />
      </div>
    {:else}
      <div
        class="grid min-h-0 flex-1 grid-rows-[minmax(0,2fr)_minmax(0,3fr)] gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] md:grid-rows-1"
      >
        <section
          class="flex min-h-0 flex-col rounded-lg border"
          aria-label="Specification"
        >
          <h3 class="border-b px-3 py-2 text-sm font-medium">Specification</h3>
          <div
            class="min-h-0 flex-1 overflow-y-auto p-3 text-sm leading-relaxed whitespace-pre-wrap"
          >
            {specification}
          </div>
        </section>
        <section
          class="flex min-h-0 flex-col overflow-hidden rounded-lg border"
          aria-label="Diagram"
        >
          {#if diagrams.length > 1}
            <Tabs.Root
              value={current?.id}
              onValueChange={(v) => (selected = v)}
              class="border-b px-2 py-1.5"
            >
              <Tabs.List class="h-8">
                {#each diagrams as d (d.id)}
                  <Tabs.Trigger value={d.id} class="px-3 text-xs"
                    >{d.label}</Tabs.Trigger
                  >
                {/each}
              </Tabs.List>
            </Tabs.Root>
          {/if}
          <div class="min-h-0 flex-1">
            {#if current}
              {#key current.id}
                <DiagramViewer
                  source={current.content}
                  title={diagrams.length === 1 ? current.label : undefined}
                />
              {/key}
            {:else}
              <p class="p-3 text-sm text-muted-foreground">No diagram.</p>
            {/if}
          </div>
        </section>
      </div>
      {#if actions}
        <div class="flex flex-wrap justify-end gap-2">{@render actions()}</div>
      {/if}
    {/if}
  </Dialog.Content>
</Dialog.Root>
