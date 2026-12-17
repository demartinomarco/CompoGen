<script lang="ts">
  import { goto } from "$app/navigation";
  import * as Table from "$lib/components/ui/table/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { formatDateTime } from "$lib/datetime";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import PaginationBar from "./PaginationBar.svelte";
  import TableScrollWrapper from "./TableScrollWrapper.svelte";
  import { setSearchSnapshotHandoff } from "$lib/stores/handoff";
  import {
    searchFeedbackLabel,
    searchSnapshotFromFeedback,
    type SearchFeedbackRow,
  } from "$lib/data/open";
  import FolderOpenIcon from "@lucide/svelte/icons/folder-open";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import { toast } from "svelte-sonner";

  /**
   * D10: the admin's rated-searches table — search results are never saved, a
   * rated search exists only as a feedback row (GET /v1/admin/feedback with
   * target_type=search). Open reopens the search in the /search snapshot view
   * (D3) from the row's S3 snapshot (settings + input + the results page) —
   * the same navigate-and-load action name as the other tables' Open.
   * Feedback is a read-only mark (the rater's rating).
   */
  type Props = {
    items: SearchFeedbackRow[];
    total: number;
    page: number;
    size: number;
    link: (params: Record<string, string | number>) => string;
  };

  let { items, total, page, size, link }: Props = $props();

  function open(row: SearchFeedbackRow) {
    const snapshot = searchSnapshotFromFeedback(row.snapshot);
    if (!snapshot) {
      toast.error("This row has no usable snapshot.");
      return;
    }
    setSearchSnapshotHandoff({
      snapshot,
      label: searchFeedbackLabel(row.username, row.created_at),
    });
    void goto("/search");
  }

  /** The S3 snapshot's settings, for the compact settings cell. */
  function settings(row: SearchFeedbackRow): string[] {
    const s = row.snapshot as {
      target?: unknown;
      query_type?: unknown;
      mode?: unknown;
      datasets?: unknown;
    } | null;
    const out: string[] = [];
    if (s?.target === "specifications" || s?.target === "diagrams")
      out.push(String(s.target));
    if (s?.query_type === "text" || s?.query_type === "diagram")
      out.push(String(s.query_type));
    if (typeof s?.mode === "string" && s.mode) out.push(s.mode);
    out.push(
      Array.isArray(s?.datasets) && s.datasets.length
        ? s.datasets.join(", ")
        : "all datasets",
    );
    return out;
  }

  /** The rated hit's rank/score, for the query cell's muted suffix. */
  function rankScore(row: SearchFeedbackRow): string | null {
    const s = row.snapshot as { rank?: number; score?: number } | null;
    if (s?.rank == null && s?.score == null) return null;
    const rank = s?.rank != null ? `#${s.rank}` : "–";
    return s?.score != null ? `${rank} · ${s.score.toFixed(3)}` : rank;
  }
</script>

{#if items.length === 0}
  <!-- F11: compact empty state with the next action (see F11 on the
       generations table). -->
  <div
    class="flex flex-col gap-3 rounded-lg border border-dashed p-4 sm:flex-row sm:items-center sm:justify-between"
  >
    <p class="text-sm text-muted-foreground">Nobody rated a search yet.</p>
    <Button
      size="sm"
      variant="outline"
      class="shrink-0"
      onclick={() => goto("/search")}>Go to Search</Button
    >
  </div>
{:else}
  <TableScrollWrapper label="Rated searches">
    <!-- Shared admin skeleton as AdminGenerationsTable (table-fixed): the
         rating mark lines up with the generations and evaluations tables.
         The rated hit's rank/score rides along in the query cell so the
         column set matches the other two tables at every width. -->
    <Table.Root class="table-fixed min-w-[45rem]">
      <Table.Header>
        <Table.Row>
          <Table.Head class="w-44">Date</Table.Head>
          <Table.Head>Query</Table.Head>
          <Table.Head class="w-24">User</Table.Head>
          <Table.Head class="hidden w-40 lg:table-cell">Settings</Table.Head>
          <Table.Head class="w-24">Rating</Table.Head>
          <!-- pr-[18px]: 8px cell padding + 10px sm-button padding, so the
               header text lines up with the Open button's label edge. -->
          <Table.Head class="w-28 text-right pr-[18px]">Actions</Table.Head>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {#each items as row (row.id)}
          {@const snap = row.snapshot as { query?: string } | null}
          {@const rs = rankScore(row)}
          <Table.Row>
            <Table.Cell
              class="text-xs"
              title={formatDateTime(row.created_at, true)}
              >{formatDateTime(row.created_at)}</Table.Cell
            >
            <Table.Cell title={snap?.query ?? undefined}>
              <span class="flex min-w-0 items-center gap-1.5">
                <span class="truncate text-xs"
                  >{snap?.query?.slice(0, 120) || "–"}</span
                >
                {#if rs}
                  <span
                    class="shrink-0 font-mono text-[10px] text-muted-foreground"
                    >{rs}</span
                  >
                {/if}
              </span>
            </Table.Cell>
            <Table.Cell class="truncate font-mono text-xs" title={row.username}
              >{row.username}</Table.Cell
            >
            <Table.Cell class="hidden lg:table-cell">
              <!-- One truncated badge + a "+N" chip (full list in the title):
                   the column is a fixed 40, so several badges would clip
                   mid-character — the ellipsis is the graceful cut. -->
              {@const badges = settings(row)}
              <span
                class="flex items-center gap-1 overflow-hidden"
                title={badges.join(", ")}
              >
                <Badge
                  variant="outline"
                  class="max-w-28 shrink-0 truncate text-[10px]"
                  >{badges[0]}</Badge
                >
                {#if badges.length > 1}
                  <Badge variant="outline" class="shrink-0 text-[10px]"
                    >+{badges.length - 1}</Badge
                  >
                {/if}
              </span>
            </Table.Cell>
            <Table.Cell>
              <!-- F11: verdict in words, not just a glyph; the Open button's
                  mechanics (fixed-height inline-flex, centred icon + word —
                  see the generations table): rated rows label themselves, an
                  unrated row explains itself on hover. -->
              {#if row.rating === "up"}
                <span
                  class="inline-flex h-8 items-center gap-1 text-xs text-green-700 dark:text-green-400"
                >
                  <ThumbsUpIcon
                    class="size-4 text-green-600"
                    aria-label="Rated up"
                  />
                  Liked
                </span>
              {:else if row.rating === "down"}
                <span
                  class="inline-flex h-8 items-center gap-1 text-xs text-red-700 dark:text-red-400"
                >
                  <ThumbsDownIcon
                    class="size-4 text-red-600"
                    aria-label="Rated down"
                  />
                  Disliked
                </span>
              {:else}
                <span
                  class="inline-flex h-8 items-center gap-1 opacity-30"
                  aria-label="No rating"
                  title="Not rated"
                >
                  <ThumbsUpIcon class="size-4" /><ThumbsDownIcon
                    class="size-4"
                  />
                </span>
              {/if}
            </Table.Cell>
            <Table.Cell class="text-right whitespace-nowrap">
              <Button
                size="sm"
                variant="ghost"
                class="h-8 gap-1"
                aria-label="Open rated search by {row.username}"
                onclick={() => open(row)}
              >
                <FolderOpenIcon class="size-4" /><span class="hidden sm:inline"
                  >Open</span
                >
              </Button>
            </Table.Cell>
          </Table.Row>
        {/each}
      </Table.Body>
    </Table.Root>
  </TableScrollWrapper>
  <PaginationBar
    {page}
    {size}
    {total}
    pageParam="searchPage"
    {link}
    label="Rated searches pagination"
  />
{/if}
