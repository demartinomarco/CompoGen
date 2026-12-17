<script lang="ts">
  import { onMount } from "svelte";
  import { MediaQuery } from "svelte/reactivity";
  import type { Snippet } from "svelte";
  import * as Sheet from "$lib/components/ui/sheet/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import XIcon from "@lucide/svelte/icons/x";

  /**
   * Right-side configuration panel shared by Generate, Evaluate and Search. On large screens it is a column
   * next to the page content; on small screens it becomes a sheet. The optional `actions` snippet is
   * rendered in the header (one row with the title on large screens; on the row below the title in the
   * mobile sheet, e.g. a compact "Reset all" button), so it stays visible and
   * reachable no matter how long the panel content gets.
   */
  let {
    open = $bindable(false),
    title = "Configuration",
    children,
    actions,
  }: {
    open?: boolean;
    title?: string;
    children: Snippet;
    actions?: Snippet;
  } = $props();

  // MediaQuery's constructor calls window.matchMedia unconditionally (no SSR
  // fallback in this Svelte version), so it can only be constructed after
  // mount: server and hydration render the undecided branch (identical DOM,
  // no mismatch), and a large screen switches to the column right after
  // mount. Child onMounts run before the page's restore-onMount, so a
  // restored `open` lands in the correct branch.
  //
  // The undecided state must render *nothing* — not the sheet branch: the
  // sheet (`Dialog` primitive) registers a bits-ui body scroll lock as soon
  // as it mounts open, and when the panel is restored open (panelOpen lives
  // in the page store, so it survives client-side navigation) the onMount
  // below flips the branch within the same flush. Svelte then tears the
  // sheet down before its deferred cleanup effect ever runs, the lock is
  // never released, and the body keeps `pointer-events: none` — the whole
  // page stops responding to clicks until a reload.
  let large = $state<MediaQuery | null>(null);
  onMount(() => {
    large = new MediaQuery("min-width: 1024px");
  });
</script>

{#if large === null}
  <!-- Undecided viewport (SSR, hydration, pre-onMount): render nothing. See
       the `large` comment — mounting the sheet here would leak its body
       scroll lock when the branch flips in the same flush. -->
{:else if large.current}
  {#if open}
    <aside
      class="flex w-80 shrink-0 flex-col border-l bg-sidebar xl:w-96"
      aria-label={title}
    >
      <!-- C7: h-12 like the page toolbars, so the two border lines align. -->
      <div class="flex h-12 items-center justify-between gap-2 border-b px-4">
        <h2 class="text-sm font-semibold">{title}</h2>
        <div class="flex items-center gap-1">
          {#if actions}
            {@render actions()}
          {/if}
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
      </div>
      <!-- scrollbar-gutter: stable reserves the scrollbar's width even while the content
           fits, so growing the content (e.g. switching examples to Similar) does not
           squeeze the column by a scrollbar's width and shift everything sideways. -->
      <!-- relative: traps position:absolute descendants (e.g. the sr-only spans
           in ToggleRow) inside this scroll container. Without a positioned
           ancestor they resolve against the ICB and escape the scroller; Firefox
           then counts them in the document's scrollable overflow even though
           the pinned layout wrapper clips, exposing a blank band below the app. -->
      <div
        class="relative min-h-0 flex-1 overflow-y-auto px-4 py-3 [scrollbar-gutter:stable]"
      >
        {@render children()}
      </div>
    </aside>
  {/if}
{:else}
  <Sheet.Root bind:open>
    <!-- w-[92vw]! : the sheet primitive carries its own data-[side=right]:w-3/4
         (attribute selector = higher specificity), which silently won and made
         every config sheet 75vw instead of the intended 92vw — at 320px that is
         240px instead of 294px. Important beats the variant. -->
    <Sheet.Content
      side="right"
      showCloseButton={false}
      class="w-[92vw]! max-w-sm gap-0 p-0"
    >
      <!-- Two header rows on small screens: title + close, then the actions
           (the built-in absolute close button would collide with them). -->
      <Sheet.Header class="gap-2 border-b">
        <div class="flex w-full items-center justify-between gap-2">
          <Sheet.Title>{title}</Sheet.Title>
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
        {#if actions}
          <div class="flex w-full items-center">
            {@render actions()}
          </div>
        {/if}
      </Sheet.Header>
      <div
        class="relative min-h-0 flex-1 overflow-y-auto px-4 py-3 [scrollbar-gutter:stable]"
      >
        {@render children()}
      </div>
    </Sheet.Content>
  </Sheet.Root>
{/if}
