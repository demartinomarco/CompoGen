<script lang="ts">
  import { goto } from "$app/navigation";
  import * as Table from "$lib/components/ui/table/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import PaginationBar from "./PaginationBar.svelte";
  import TableScrollWrapper from "./TableScrollWrapper.svelte";
  import { api, unwrap } from "$lib/api/client";
  import { setGenerateSnapshotHandoff } from "$lib/stores/handoff";
  import {
    adminGenerationLabel,
    recordFromGenerationSnapshot,
    snapshotLabel,
    snapshotSpecification,
  } from "$lib/data/open";
  import type {
    AdminGenerationSummary,
    GenerationRecord,
  } from "$lib/api/schema";
  import FolderOpenIcon from "@lucide/svelte/icons/folder-open";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import { toast } from "svelte-sonner";

  /**
   * D8: the admin's generations table — every user's saved generations plus
   * rated-but-unsaved rows (source "feedback", badged "unsaved"). Open
   * reopens a row in the Generate snapshot view (D1): saved rows through the
   * admin full-record endpoint, feedback rows through the snapshot adapter.
   * Feedback is a read-only mark (the owner's rating), not an interactive
   * button — the like belongs to the row's owner.
   */
  type Props = {
    items: AdminGenerationSummary[];
    total: number;
    page: number;
    size: number;
    /** Current user id — savedId is only handed out for one's own saved rows. */
    me: string;
    link: (params: Record<string, string | number>) => string;
  };

  let { items, total, page, size, me, link }: Props = $props();

  async function open(row: AdminGenerationSummary) {
    try {
      let record: GenerationRecord | null;
      // savedId only for one's own saved rows: reopening someone else's item
      // makes Save create an admin-owned copy and a like the admin's own
      // feedback row (intended); feedback rows never have a saved row.
      let savedId: string | null = null;
      let label: string;
      if (row.source === "saved") {
        record = unwrap(
          await api.GET("/v1/admin/generations/{generation_id}", {
            params: { path: { generation_id: row.id } },
          }),
        );
        savedId = row.user_id === me ? row.id : null;
        label = adminGenerationLabel(row.name, row.username, row.created_at);
      } else {
        record = recordFromGenerationSnapshot(row.snapshot, row);
        label = snapshotLabel(row.username, row.created_at);
      }
      if (!record) {
        toast.error("This row has no usable snapshot.");
        return;
      }
      setGenerateSnapshotHandoff({ record, savedId, label });
      await goto("/generate?from=data");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
</script>

{#if items.length === 0}
  <p class="text-sm text-muted-foreground">
    Nothing saved or rated by anyone yet.
  </p>
{:else}
  <TableScrollWrapper label="All saved generations">
    <!-- Shared admin skeleton (table-fixed + fixed column widths): Date ·
         content · User · extra (lg+) · Feedback · Actions — so the feedback
         mark sits at the same x in all three admin tables. min-w keeps the
         name column readable while the wrapper scrolls on narrow screens
         (the wrapper shows edge fades + chevrons while it scrolls). -->
    <Table.Root class="table-fixed min-w-[45rem]">
      <Table.Header>
        <Table.Row>
          <Table.Head class="w-44">Date</Table.Head>
          <Table.Head>Name / spec</Table.Head>
          <Table.Head class="w-24">User</Table.Head>
          <Table.Head class="hidden w-40 lg:table-cell">Model</Table.Head>
          <Table.Head class="w-20">Feedback</Table.Head>
          <!-- pr-[18px]: 8px cell padding + 10px sm-button padding, so the
               header text lines up with the Open button's label edge. -->
          <Table.Head class="w-28 text-right pr-[18px]">Actions</Table.Head>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {#each items as row (row.id)}
          {@const spec =
            row.source === "feedback"
              ? snapshotSpecification(row.snapshot)
              : null}
          <Table.Row>
            <Table.Cell class="text-xs"
              >{new Date(row.created_at).toLocaleString()}</Table.Cell
            >
            <Table.Cell>
              <span class="flex min-w-0 items-center gap-1.5">
                <span
                  class="min-w-0 truncate font-medium"
                  title={row.name ?? spec ?? undefined}
                  >{row.name ?? spec ?? "–"}</span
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
            <Table.Cell class="hidden truncate font-mono text-xs lg:table-cell"
              >{row.model ?? "–"}</Table.Cell
            >
            <Table.Cell>
              <span class="inline-flex items-center gap-1">
                {#if row.rating === "up"}
                  <ThumbsUpIcon
                    class="size-4 text-green-600"
                    aria-label="Liked by the owner"
                  />
                {:else if row.rating === "down"}
                  <ThumbsDownIcon
                    class="size-4 text-red-600"
                    aria-label="Disliked by the owner"
                  />
                {:else}
                  <span
                    class="inline-flex items-center gap-1 opacity-30"
                    aria-label="Not rated"
                  >
                    <ThumbsUpIcon class="size-4" /><ThumbsDownIcon
                      class="size-4"
                    />
                  </span>
                {/if}
              </span>
            </Table.Cell>
            <Table.Cell class="text-right whitespace-nowrap">
              <Button
                size="sm"
                variant="ghost"
                class="h-8 gap-1"
                aria-label="Open {row.name?.trim() ||
                  'snapshot'} by {row.username}"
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
    pageParam="page"
    {link}
    label="All generations pagination"
  />
{/if}
