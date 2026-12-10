<script lang="ts">
  import { goto } from "$app/navigation";
  import * as Table from "$lib/components/ui/table/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import PaginationBar from "./PaginationBar.svelte";
  import { setSearchSnapshotHandoff } from "$lib/stores/handoff";
  import {
    searchFeedbackLabel,
    searchSnapshotFromFeedback,
    type SearchFeedbackRow,
  } from "$lib/data/open";
  import EyeIcon from "@lucide/svelte/icons/eye";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import { toast } from "svelte-sonner";

  /**
   * D10: the admin's rated-searches table — search results are never saved, a
   * rated search exists only as a feedback row (GET /v1/admin/feedback with
   * target_type=search). View reopens the search in the /search snapshot view
   * (D3) from the row's S3 snapshot (settings + input + the results page).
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

  function view(row: SearchFeedbackRow) {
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

  /** The S3 snapshot's settings, for the compact badges. */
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
</script>

{#if items.length === 0}
  <p class="text-sm text-muted-foreground">Nobody rated a search yet.</p>
{:else}
  <div class="overflow-x-auto rounded-lg border">
    <Table.Root>
      <Table.Header>
        <Table.Row>
          <Table.Head>Date</Table.Head>
          <Table.Head>Rating</Table.Head>
          <Table.Head>User</Table.Head>
          <Table.Head>Query</Table.Head>
          <Table.Head class="hidden md:table-cell">Settings</Table.Head>
          <Table.Head class="hidden lg:table-cell">Rank / score</Table.Head>
          <Table.Head class="text-right">Actions</Table.Head>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {#each items as row (row.id)}
          {@const snap = row.snapshot as {
            query?: string;
            rank?: number;
            score?: number;
          } | null}
          <Table.Row>
            <Table.Cell class="text-xs"
              >{new Date(row.created_at).toLocaleString()}</Table.Cell
            >
            <Table.Cell>
              {#if row.rating === "up"}
                <ThumbsUpIcon
                  class="size-4 text-green-600"
                  aria-label="Rated up"
                />
              {:else if row.rating === "down"}
                <ThumbsDownIcon
                  class="size-4 text-red-600"
                  aria-label="Rated down"
                />
              {:else}
                <span
                  class="inline-flex gap-1 opacity-30"
                  aria-label="No rating"
                >
                  <ThumbsUpIcon class="size-4" /><ThumbsDownIcon
                    class="size-4"
                  />
                </span>
              {/if}
            </Table.Cell>
            <Table.Cell
              class="max-w-32 truncate font-mono text-xs"
              title={row.username}>{row.username}</Table.Cell
            >
            <Table.Cell
              class="max-w-64 truncate text-xs"
              title={snap?.query ?? undefined}
              >{snap?.query?.slice(0, 120) || "–"}</Table.Cell
            >
            <Table.Cell class="hidden md:table-cell">
              <span class="flex flex-wrap gap-1">
                {#each settings(row) as s (s)}
                  <Badge variant="outline" class="text-[10px]">{s}</Badge>
                {/each}
              </span>
            </Table.Cell>
            <Table.Cell
              class="hidden font-mono text-xs whitespace-nowrap lg:table-cell"
            >
              {snap?.rank != null ? `#${snap.rank}` : "–"}{snap?.score != null
                ? ` · ${snap.score.toFixed(3)}`
                : ""}
            </Table.Cell>
            <Table.Cell class="text-right whitespace-nowrap">
              <Button
                size="sm"
                variant="ghost"
                class="h-8 gap-1"
                onclick={() => view(row)}
              >
                <EyeIcon class="size-4" /><span class="hidden sm:inline"
                  >View</span
                >
              </Button>
            </Table.Cell>
          </Table.Row>
        {/each}
      </Table.Body>
    </Table.Root>
  </div>
  <PaginationBar
    {page}
    {size}
    {total}
    pageParam="searchPage"
    {link}
    label="Rated searches pagination"
  />
{/if}
