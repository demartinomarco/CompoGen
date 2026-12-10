<script lang="ts">
  import type { Snippet } from "svelte";
  import { onMount } from "svelte";
  import ChevronLeftIcon from "@lucide/svelte/icons/chevron-left";
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";

  /**
   * Wraps a horizontally scrollable table (responsive audit F1/#2). The wide
   * tables are deliberate — column alignment and a readable name column beat
   * squeezing — but a silent scroll is undiscoverable: overlay scrollbars give
   * no hint until a swipe starts, and the trailing Feedback/Actions columns
   * just look like the table ends at the screen edge. The edge fades with
   * chevrons appear whenever there is more content in that direction and
   * disappear at the edges, so the scroll is visible without changing the
   * layout at wide widths (they only render while actually scrollable).
   *
   * The shadcn Table.Root renders its own overflow-x-auto container inside
   * (`[data-slot="table-container"]`) and that is what actually scrolls — the
   * wrapper's own box never does — so the scroll listener and observer attach
   * to that element when present (fallback: the wrapper's own box).
   */
  let { children, label = "table" }: { children: Snippet; label?: string } =
    $props();

  let holder = $state<HTMLDivElement | null>(null);
  let box = $state<HTMLDivElement | null>(null);
  let moreLeft = $state(false);
  let moreRight = $state(false);

  function scrollEl(): HTMLElement | null {
    return (
      holder?.querySelector("[data-slot='table-container']") ?? box ?? null
    );
  }

  function update() {
    const el = scrollEl();
    if (!el) return;
    moreLeft = el.scrollLeft > 4;
    moreRight = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
  }

  onMount(() => {
    update();
    const el = scrollEl();
    const ro = new ResizeObserver(update);
    if (el) {
      ro.observe(el);
      el.addEventListener("scroll", update, { passive: true });
    }
    if (holder) ro.observe(holder);
    return () => {
      ro.disconnect();
      el?.removeEventListener("scroll", update);
    };
  });
</script>

<div bind:this={holder} class="relative min-w-0">
  <div
    bind:this={box}
    class="overflow-x-auto rounded-lg border"
    role="group"
    aria-label="{label} — scrolls horizontally on narrow screens"
  >
    {@render children()}
  </div>
  {#if moreRight}
    <div
      class="pointer-events-none absolute inset-y-0 right-0 flex w-12 items-center justify-end rounded-r-lg bg-gradient-to-l from-background via-background/75 to-transparent pr-1"
      aria-hidden="true"
    >
      <ChevronRightIcon class="size-4 text-muted-foreground" />
    </div>
  {/if}
  {#if moreLeft}
    <div
      class="pointer-events-none absolute inset-y-0 left-0 flex w-12 items-center rounded-l-lg bg-gradient-to-r from-background via-background/75 to-transparent pl-1"
      aria-hidden="true"
    >
      <ChevronLeftIcon class="size-4 text-muted-foreground" />
    </div>
  {/if}
</div>
