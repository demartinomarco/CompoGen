<script lang="ts">
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import PlantUmlImage from "./PlantUmlImage.svelte";
  import DiagramGraph from "./DiagramGraph.svelte";
  import CopyIcon from "@lucide/svelte/icons/copy";
  import type { Snippet } from "svelte";
  import { toast } from "svelte-sonner";

  type View = "code" | "image" | "graph";

  let {
    source = $bindable(""),
    editable = false,
    view = $bindable<View>("image"),
    placeholder = "@startuml\n[Component] -- Interface_I\n@enduml",
    title,
    actions,
    class: className = "",
  }: {
    source?: string;
    editable?: boolean;
    view?: View;
    placeholder?: string;
    title?: string;
    actions?: Snippet;
    class?: string;
  } = $props();

  async function copy() {
    await navigator.clipboard.writeText(source);
    toast.success("PlantUML copied");
  }
</script>

<Tabs.Root
  value={view}
  onValueChange={(v) => (view = v as View)}
  class="flex h-full min-h-0 flex-col gap-0 {className}"
>
  <!-- C12: single-row header — the workbench pages moved their titles outside
       the card; nowrap keeps the toolbar on one line inside the card. At
       phone widths the tabs tightens (px-2) and the title drops a step so the
       card name ("Generated"/"Reference") survives 320px instead of
       truncating to a single letter. -->
  <div class="flex flex-nowrap items-center gap-2 border-b px-2 py-1.5">
    {#if title}<span
        class="mr-1 min-w-0 truncate text-xs font-medium sm:text-sm"
        >{title}</span
      >{/if}
    <Tabs.List class="h-8">
      <Tabs.Trigger value="code" class="px-2 text-xs sm:px-3">Code</Tabs.Trigger
      >
      <Tabs.Trigger value="image" class="px-2 text-xs sm:px-3"
        >Image</Tabs.Trigger
      >
      <Tabs.Trigger value="graph" class="px-2 text-xs sm:px-3"
        >Graph</Tabs.Trigger
      >
    </Tabs.List>
    <div class="ml-auto flex items-center gap-1">
      {@render actions?.()}
      <Button
        size="icon"
        variant="ghost"
        class="size-8"
        aria-label="Copy PlantUML"
        disabled={!source}
        onclick={copy}
      >
        <CopyIcon class="size-4" />
      </Button>
    </div>
  </div>
  <div class="relative min-h-0 flex-1">
    <Tabs.Content value="code" class="h-full">
      {#if editable}
        <Textarea
          bind:value={source}
          {placeholder}
          spellcheck={false}
          aria-label="PlantUML code"
          class="h-full min-h-64 field-sizing-fixed resize-none rounded-none border-0 font-mono text-xs leading-relaxed shadow-none focus-visible:ring-0"
        />
      {:else}
        <pre
          class="h-full min-h-64 overflow-auto p-3 font-mono text-xs leading-relaxed whitespace-pre">{source ||
            "No diagram yet."}</pre>
      {/if}
    </Tabs.Content>
    <Tabs.Content value="image" class="h-full">
      <PlantUmlImage {source} onUseGraph={() => (view = "graph")} />
    </Tabs.Content>
    <Tabs.Content value="graph" class="h-full">
      {#if view === "graph"}
        <DiagramGraph {source} />
      {/if}
    </Tabs.Content>
  </div>
</Tabs.Root>
