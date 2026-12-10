<script lang="ts">
  import { goto } from "$app/navigation";
  import { Button } from "$lib/components/ui/button/index.js";
  import * as Select from "$lib/components/ui/select/index.js";
  import ChevronLeftIcon from "@lucide/svelte/icons/chevron-left";
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";
  import ChevronsLeftIcon from "@lucide/svelte/icons/chevrons-left";
  import ChevronsRightIcon from "@lucide/svelte/icons/chevrons-right";

  /**
   * Shared pagination bar for the /data tables (D6): a page-size select
   * (10/20/50) plus ⏮ ◀ "Page X of Y" ▶ ⏭. All state lives in the URL — the
   * bar only builds hrefs through the page's `link` helper, so every table
   * paginates server-side like the rest of the page. Changing the size jumps
   * back to page 1 (the new size invalidates the current position).
   */
  type Props = {
    /** 1-based current page of this table. */
    page: number;
    /** Rows per page. */
    size: number;
    /** Total rows across all pages. */
    total: number;
    /** URL param holding this table's page number ("page", "evPage", …). */
    pageParam: string;
    /** Builds a URL (path + query) from param overrides. */
    link: (params: Record<string, string | number>) => string;
    /** Accessible name of the nav. */
    label: string;
  };

  let { page, size, total, pageParam, link, label }: Props = $props();

  const totalPages = $derived(Math.max(1, Math.ceil(total / size)));

  const before = $derived([
    {
      target: 1,
      label: "First page",
      enabled: page > 1,
      Icon: ChevronsLeftIcon,
    },
    {
      target: page - 1,
      label: "Previous page",
      enabled: page > 1,
      Icon: ChevronLeftIcon,
    },
  ]);
  const after = $derived([
    {
      target: page + 1,
      label: "Next page",
      enabled: page < totalPages,
      Icon: ChevronRightIcon,
    },
    {
      target: totalPages,
      label: "Last page",
      enabled: page < totalPages,
      Icon: ChevronsRightIcon,
    },
  ]);

  function changeSize(value: string) {
    const n = Number(value);
    if (!n || n === size) return;
    void goto(link({ [pageParam]: 1, size: n }), {
      replaceState: true,
      keepFocus: true,
      noScroll: true,
    });
  }
</script>

<nav
  class="flex flex-wrap items-center justify-center gap-1.5"
  aria-label={label}
>
  <Select.Root type="single" value={String(size)} onValueChange={changeSize}>
    <!-- Styled like the outline icon buttons next to it (same h-8, rounded-lg
         and border/hover colours); the list itself sizes to its options
         (anchorWidth=false) so "50 / page" stays on one line. -->
    <Select.Trigger
      class="w-28 border-border bg-background hover:bg-muted hover:text-foreground dark:bg-input/30 dark:border-input dark:hover:bg-input/50 aria-expanded:bg-muted aria-expanded:text-foreground"
      aria-label="Rows per page"
    >
      {size} / page
    </Select.Trigger>
    <Select.Content anchorWidth={false}>
      {#each [10, 20, 50] as n (n)}
        <Select.Item value={String(n)} label={`${n} / page`}>
          {n} / page
        </Select.Item>
      {/each}
    </Select.Content>
  </Select.Root>
  {#each before as step (step.label)}
    {#if step.enabled}
      <Button
        variant="outline"
        size="icon"
        class="size-8"
        href={link({ [pageParam]: step.target })}
        aria-label={step.label}
      >
        <step.Icon class="size-4" />
      </Button>
    {:else}
      <Button
        variant="outline"
        size="icon"
        class="size-8"
        disabled
        aria-label={step.label}
      >
        <step.Icon class="size-4" />
      </Button>
    {/if}
  {/each}
  <span class="px-1 text-sm tabular-nums">Page {page} of {totalPages}</span>
  {#each after as step (step.label)}
    {#if step.enabled}
      <Button
        variant="outline"
        size="icon"
        class="size-8"
        href={link({ [pageParam]: step.target })}
        aria-label={step.label}
      >
        <step.Icon class="size-4" />
      </Button>
    {:else}
      <Button
        variant="outline"
        size="icon"
        class="size-8"
        disabled
        aria-label={step.label}
      >
        <step.Icon class="size-4" />
      </Button>
    {/if}
  {/each}
</nav>
