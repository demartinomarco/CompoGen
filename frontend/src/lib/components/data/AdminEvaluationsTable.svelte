<script lang="ts">
  import { goto } from "$app/navigation";
  import * as Table from "$lib/components/ui/table/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { formatDateTime } from "$lib/datetime";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import PaginationBar from "./PaginationBar.svelte";
  import TableScrollWrapper from "./TableScrollWrapper.svelte";
  import { api, unwrap } from "$lib/api/client";
  import { setEvaluationSnapshotHandoff } from "$lib/stores/handoff";
  import {
    adminEvaluationLabel,
    evaluationFromSnapshot,
    snapshotLabel,
  } from "$lib/data/open";
  import type {
    AdminEvaluationSummary,
    SavedEvaluation,
  } from "$lib/api/schema";
  import FolderOpenIcon from "@lucide/svelte/icons/folder-open";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import { toast } from "svelte-sonner";

  /**
   * D9: the admin's evaluations table — every user's saved evaluations plus
   * rated-but-unsaved rows (source "feedback", badged "unsaved"). Open reopens
   * a row in the Evaluate snapshot view (D2): saved rows through the admin
   * full-record endpoint, feedback rows through their full-report snapshot.
   * Feedback is a read-only mark (the owner's rating).
   */
  type Props = {
    items: AdminEvaluationSummary[];
    total: number;
    page: number;
    size: number;
    /** Current user id — savedId is only handed out for one's own saved rows. */
    me: string;
    link: (params: Record<string, string | number>) => string;
  };

  let { items, total, page, size, me, link }: Props = $props();

  async function open(row: AdminEvaluationSummary) {
    try {
      let evaluation: SavedEvaluation | null;
      // savedId only for one's own saved rows: reopening someone else's item
      // makes Save create an admin-owned copy and a like the admin's own
      // feedback row (intended); feedback rows never have a saved row.
      let savedId: string | null = null;
      let label: string;
      if (row.source === "saved") {
        evaluation = unwrap(
          await api.GET("/v1/admin/evaluations/{evaluation_id}", {
            params: { path: { evaluation_id: row.id } },
          }),
        );
        savedId = row.user_id === me ? row.id : null;
        label = adminEvaluationLabel(row.username, row.created_at);
      } else {
        evaluation = evaluationFromSnapshot(row);
        label = snapshotLabel(row.username, row.created_at);
      }
      if (!evaluation) {
        toast.error("This row has no usable snapshot.");
        return;
      }
      setEvaluationSnapshotHandoff({ evaluation, savedId, label });
      await goto("/evaluate?from=data");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
</script>

{#if items.length === 0}
  <!-- F11: compact empty state with the next action (see F11 on the
       generations table): the workbench that creates content is the way out. -->
  <div
    class="flex flex-col gap-3 rounded-lg border border-dashed p-4 sm:flex-row sm:items-center sm:justify-between"
  >
    <p class="text-sm text-muted-foreground">
      Nothing saved or rated by anyone yet.
    </p>
    <Button
      size="sm"
      variant="outline"
      class="shrink-0"
      onclick={() => goto("/evaluate")}>Go to Evaluate</Button
    >
  </div>
{:else}
  <TableScrollWrapper label="All saved evaluations">
    <!-- Shared admin skeleton as AdminGenerationsTable (table-fixed): the
         feedback mark lines up with the generations and searches tables. -->
    <Table.Root class="table-fixed min-w-[45rem]">
      <Table.Header>
        <Table.Row>
          <Table.Head class="w-44">Date</Table.Head>
          <Table.Head>Metrics</Table.Head>
          <Table.Head class="w-24">User</Table.Head>
          <Table.Head class="hidden w-40 lg:table-cell">Reference</Table.Head>
          <Table.Head class="w-24">Feedback</Table.Head>
          <!-- pr-[18px]: 8px cell padding + 10px sm-button padding, so the
               header text lines up with the Open button's label edge. -->
          <Table.Head class="w-28 text-right pr-[18px]">Actions</Table.Head>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {#each items as row (row.id)}
          <Table.Row>
            <Table.Cell
              class="text-xs"
              title={formatDateTime(row.created_at, true)}
              >{formatDateTime(row.created_at)}</Table.Cell
            >
            <Table.Cell>
              <span class="flex min-w-0 items-center gap-1.5">
                <span
                  class="min-w-0 truncate text-xs"
                  title={row.metrics?.join(", ")}
                  >{row.metrics?.join(", ") || "–"}</span
                >
                {#if row.source === "feedback"}
                  <Badge
                    variant="secondary"
                    class="ml-auto shrink-0 text-[10px]">unsaved</Badge
                  >
                {/if}
              </span>
            </Table.Cell>
            <Table.Cell class="truncate font-mono text-xs" title={row.username}
              >{row.username}</Table.Cell
            >
            <Table.Cell class="hidden truncate font-mono text-xs lg:table-cell">
              {#if row.reference_item_id}
                <span title={row.reference_diagram_id ?? undefined}>
                  {row.reference_item_id}{row.reference_diagram_id
                    ? `/${row.reference_diagram_id}`
                    : ""}
                </span>
              {:else if row.has_reference_text}
                <span class="text-muted-foreground">pasted text</span>
              {:else}
                –
              {/if}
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
                    aria-label="Liked by the owner"
                  />
                  Liked
                </span>
              {:else if row.rating === "down"}
                <span
                  class="inline-flex h-8 items-center gap-1 text-xs text-red-700 dark:text-red-400"
                >
                  <ThumbsDownIcon
                    class="size-4 text-red-600"
                    aria-label="Disliked by the owner"
                  />
                  Disliked
                </span>
              {:else}
                <span
                  class="inline-flex h-8 items-center gap-1 opacity-30"
                  aria-label="Not rated"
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
                aria-label="Open evaluation by {row.username}"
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
    pageParam="evPage"
    {link}
    label="All evaluations pagination"
  />
{/if}
