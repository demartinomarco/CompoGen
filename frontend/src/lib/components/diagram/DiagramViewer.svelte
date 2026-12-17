<script lang="ts">
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import PlantUmlImage from "./PlantUmlImage.svelte";
  import DiagramGraph from "./DiagramGraph.svelte";
  import CopyIcon from "@lucide/svelte/icons/copy";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import type { Snippet } from "svelte";
  import { toast } from "svelte-sonner";

  type View = "code" | "image" | "graph";

  let {
    source = $bindable(""),
    editable = false,
    view = $bindable<View>("image"),
    // F4: an instructional sentence, never sample code — a PlantUML snippet in
    // the empty textarea read as loaded content (audit F4).
    placeholder = "Paste PlantUML code here.",
    title,
    actions,
    subheader,
    collapsible = false,
    collapsed = false,
    onToggleCollapsed,
    class: className = "",
  }: {
    source?: string;
    editable?: boolean;
    view?: View;
    placeholder?: string;
    title?: string;
    actions?: Snippet;
    /** F3: extra control strip under the single-row header (the header itself
     * stays nowrap, so a labeled select plus its actions would clip at narrow
     * pane widths); rendered only when provided. */
    subheader?: Snippet;
    /** F3: chevron at the header's right edge collapses the card to its
     * header row (tabs, actions and body hidden); one-way — the owner flips
     * `collapsed` in `onToggleCollapsed`. */
    collapsible?: boolean;
    collapsed?: boolean;
    onToggleCollapsed?: (collapsed: boolean) => void;
    class?: string;
  } = $props();

  const chromeHidden = $derived(collapsible && collapsed);

  /** Legacy fallback for non-secure origins (http:// over a LAN/hostname):
   * navigator.clipboard only exists in secure contexts, so there writeText
   * would throw before any feedback. A hidden textarea + execCommand still
   * copies there. Deprecated, but the only route without https/localhost. */
  function legacyCopy(text: string): boolean {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    // Uninitialized: try/catch always assigns, and a seed value here is dead.
    let ok: boolean;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    ta.remove();
    return ok;
  }

  async function copy() {
    let ok = true;
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(source);
      } catch {
        ok = false;
      }
    } else {
      ok = legacyCopy(source);
    }
    if (ok) toast.success("PlantUML copied");
    else toast.error("Could not copy — select the code and copy manually");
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
  <!-- F3/review: like the thinking-steps accordion, the whole header row is
       the toggle (clicks on its own buttons — tabs, copy — still act on
       themselves); the chevron carries no hover of its own. Keyboard users
       get the toggle from the chevron button, so the row handler below is a
       pointer convenience on a non-interactive div. -->
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div
    class="flex flex-nowrap items-center gap-2 px-2 py-1.5 {chromeHidden
      ? ''
      : 'border-b'} {collapsible ? 'cursor-pointer' : ''}"
    onclick={collapsible
      ? (e) => {
          if ((e.target as Element).closest("button, a, input, select")) return;
          onToggleCollapsed?.(!collapsed);
        }
      : undefined}
  >
    {#if title}<span
        class="mr-1 min-w-0 truncate text-xs font-medium sm:text-sm"
        >{title}</span
      >{/if}
    {#if !chromeHidden}
      <Tabs.List class="h-8">
        <Tabs.Trigger value="code" class="px-2 text-xs sm:px-3"
          >Code</Tabs.Trigger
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
    {/if}
    {#if collapsible}
      <Button
        size="icon"
        variant="ghost"
        class={chromeHidden
          ? "ml-auto size-8 hover:bg-transparent"
          : "size-8 hover:bg-transparent"}
        aria-label={collapsed ? "Expand card" : "Collapse card"}
        onclick={() => onToggleCollapsed?.(!collapsed)}
      >
        <!-- Accordion parity: caret down while closed, up while open. -->
        <ChevronDownIcon
          class="size-4 transition-transform {collapsed ? '' : 'rotate-180'}"
        />
      </Button>
    {/if}
  </div>
  {#if !chromeHidden && subheader}
    <div class="flex flex-wrap items-center gap-2 border-b px-2 py-1.5">
      {@render subheader()}
    </div>
  {/if}
  {#if !chromeHidden}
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
        {:else if source}
          <pre
            class="h-full min-h-64 overflow-auto p-3 font-mono text-xs leading-relaxed whitespace-pre">{source}</pre>
        {:else}
          <!-- F4: an empty well, not code-shaped text: a dashed box says
               "nothing here yet" without resembling content. -->
          <div class="flex h-full min-h-64 items-center justify-center p-4">
            <span
              class="rounded-lg border border-dashed px-4 py-2 text-xs text-muted-foreground"
              >No diagram yet.</span
            >
          </div>
        {/if}
      </Tabs.Content>
      <Tabs.Content value="image" class="h-full">
        <PlantUmlImage
          {source}
          filename={title}
          onUseGraph={() => (view = "graph")}
        />
      </Tabs.Content>
      <Tabs.Content value="graph" class="h-full">
        {#if view === "graph"}
          <DiagramGraph {source} />
        {/if}
      </Tabs.Content>
    </div>
  {/if}
</Tabs.Root>
