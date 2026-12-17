<script lang="ts">
  import { goto, invalidateAll } from "$app/navigation";
  import { page } from "$app/state";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import * as Table from "$lib/components/ui/table/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import ItemViewerDialog from "$lib/components/items/ItemViewerDialog.svelte";
  import MetricReport from "$lib/components/evaluation/MetricReport.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import PaginationBar from "$lib/components/data/PaginationBar.svelte";
  import TableScrollWrapper from "$lib/components/data/TableScrollWrapper.svelte";
  import AdminGenerationsTable from "$lib/components/data/AdminGenerationsTable.svelte";
  import AdminEvaluationsTable from "$lib/components/data/AdminEvaluationsTable.svelte";
  import AdminSearchTable from "$lib/components/data/AdminSearchTable.svelte";
  import { api, unwrap } from "$lib/api/client";
  import { formatDateTime } from "$lib/datetime";
  import {
    setEvaluateHandoff,
    setEvaluationSnapshotHandoff,
    setGenerateSnapshotHandoff,
  } from "$lib/stores/handoff";
  import { ownEvaluationLabel, ownGenerationLabel } from "$lib/data/open";
  import type {
    EvaluationSummary,
    GenerationRecord,
    GenerationSummary,
    SavedEvaluation,
  } from "$lib/api/schema";
  import ArrowUpDownIcon from "@lucide/svelte/icons/arrow-up-down";
  import ArrowUpIcon from "@lucide/svelte/icons/arrow-up";
  import ArrowDownIcon from "@lucide/svelte/icons/arrow-down";
  import EyeIcon from "@lucide/svelte/icons/eye";
  import FolderOpenIcon from "@lucide/svelte/icons/folder-open";
  import ScaleIcon from "@lucide/svelte/icons/scale";
  import PencilIcon from "@lucide/svelte/icons/pencil";
  import Trash2Icon from "@lucide/svelte/icons/trash-2";
  import { toast } from "svelte-sonner";

  let { data } = $props();

  let viewerOpen = $state(false);
  let viewerRecord = $state<GenerationRecord | null>(null);
  let viewerName = $state("");
  let viewerLoading = $state(false);
  let viewerError = $state("");

  let renameTarget = $state<GenerationSummary | null>(null);
  let renameValue = $state("");
  let deleteTarget = $state<GenerationSummary | null>(null);

  // Saved evaluations (they used to be invisible anywhere: only the generations were listed).
  let evViewerOpen = $state(false);
  let evViewer = $state<SavedEvaluation | null>(null);
  let evViewerLoading = $state(false);
  let evViewerError = $state("");
  let evDeleteTarget = $state<EvaluationSummary | null>(null);

  function link(params: Record<string, string | number>) {
    const url = new URL(page.url);
    for (const [k, v] of Object.entries(params))
      url.searchParams.set(k, String(v));
    return url.pathname + url.search;
  }

  function sortLink(column: "date" | "title") {
    const order =
      data.sort === column && data.order === "desc" ? "asc" : "desc";
    return link({ sort: column, order, page: 1 });
  }

  async function loadRecord(id: string) {
    return unwrap(
      await api.GET("/v1/generations/{generation_id}", {
        params: { path: { generation_id: id } },
      }),
    );
  }

  // D7: reopen a saved item in its workbench as a snapshot view (D1/D2) —
  // the handoff carries everything, so the target page runs nothing.
  async function openGeneration(item: GenerationSummary) {
    try {
      const record = await loadRecord(item.id);
      setGenerateSnapshotHandoff({
        record,
        savedId: item.id,
        label: ownGenerationLabel(item.name),
      });
      await goto("/generate?from=data");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  async function openEvaluation(item: EvaluationSummary) {
    try {
      const evaluation = unwrap(
        await api.GET("/v1/evaluations/{evaluation_id}", {
          params: { path: { evaluation_id: item.id } },
        }),
      );
      setEvaluationSnapshotHandoff({
        evaluation,
        savedId: item.id,
        label: ownEvaluationLabel(item.created_at),
      });
      await goto("/evaluate?from=data");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  async function view(item: GenerationSummary) {
    viewerOpen = true;
    viewerLoading = true;
    viewerError = "";
    viewerName = item.name;
    viewerRecord = null;
    try {
      viewerRecord = await loadRecord(item.id);
    } catch (e) {
      viewerError = (e as Error).message;
    } finally {
      viewerLoading = false;
    }
  }

  async function evaluate(item: GenerationSummary) {
    try {
      const record = await loadRecord(item.id);
      setEvaluateHandoff({
        specification: record.config.specification,
        candidate: record.diagram ?? "",
        sourceItemId: record.config.source_item_id ?? null,
        generationId: item.id,
        generationName: item.name,
      });
      await goto("/evaluate?from=data");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  async function rename(event: SubmitEvent) {
    event.preventDefault();
    if (!renameTarget) return;
    try {
      unwrap(
        await api.PATCH("/v1/generations/{generation_id}", {
          params: { path: { generation_id: renameTarget.id } },
          body: { name: renameValue.trim() },
        }),
      );
      renameTarget = null;
      await invalidateAll();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  async function remove() {
    if (!deleteTarget) return;
    try {
      const result = await api.DELETE("/v1/generations/{generation_id}", {
        params: { path: { generation_id: deleteTarget.id } },
      });
      if (!result.response.ok) unwrap(result);
      toast.success(`Deleted “${deleteTarget.name}”`);
      deleteTarget = null;
      await invalidateAll();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  async function viewEvaluation(item: EvaluationSummary) {
    evViewerOpen = true;
    evViewerLoading = true;
    evViewerError = "";
    evViewer = null;
    try {
      evViewer = unwrap(
        await api.GET("/v1/evaluations/{evaluation_id}", {
          params: { path: { evaluation_id: item.id } },
        }),
      );
    } catch (e) {
      evViewerError = (e as Error).message;
    } finally {
      evViewerLoading = false;
    }
  }

  async function removeEvaluation() {
    if (!evDeleteTarget) return;
    try {
      const result = await api.DELETE("/v1/evaluations/{evaluation_id}", {
        params: { path: { evaluation_id: evDeleteTarget.id } },
      });
      if (!result.response.ok) unwrap(result);
      toast.success("Evaluation deleted");
      evDeleteTarget = null;
      await invalidateAll();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
</script>

<svelte:head><title>Data · CompoGen</title></svelte:head>

{#snippet sortIcon(column: "date" | "title")}
  {#if data.sort !== column}
    <ArrowUpDownIcon class="size-3.5 opacity-50" />
  {:else if data.order === "asc"}
    <ArrowUpIcon class="size-3.5" />
  {:else}
    <ArrowDownIcon class="size-3.5" />
  {/if}
{/snippet}

<!-- F7: page shell — the same toolbar band the workbench routes use (48px at
     lg+, growing instead of spilling below), with the title and a one-line
     description. The inner wrapper shares the content container's max-width
     and gutter, so the title sits exactly on the content's left edge at
     every width. -->
<div class="flex border-b lg:min-h-12">
  <div
    class="mx-auto flex w-full max-w-7xl flex-wrap items-center gap-x-3 px-3 py-2 md:px-6"
  >
    <h1 class="text-base font-semibold">Data</h1>
    <p class="text-xs text-muted-foreground">
      Saved generations, evaluations and rated searches.
    </p>
  </div>
</div>

<div
  class="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-4 px-3 py-4 md:px-6"
>
  <!-- F11: the count rides with the section title at the table's left edge
       instead of floating alone at the container's right margin. -->
  <div class="flex items-baseline gap-3">
    <h2 class="text-base font-semibold">
      {data.isAdmin ? "All saved generations" : "My saved generations"}
    </h2>
    {#if !data.pending}<span class="text-xs text-muted-foreground"
        >{data.isAdmin ? data.adminTotal : data.total} saved</span
      >{/if}
  </div>

  {#if data.pending}
    <Alert.Root>
      <Alert.Title>Waiting for authorization</Alert.Title>
      <Alert.Description>
        An administrator must authorize your account before you can save
        generations.
      </Alert.Description>
    </Alert.Root>
  {:else if data.isAdmin}
    <!-- D8: the admin's union table — everyone's saved generations plus
         rated-but-unsaved feedback rows (Open reopens them in /generate). -->
    <AdminGenerationsTable
      items={data.adminItems ?? []}
      total={data.adminTotal}
      page={data.page}
      size={data.size}
      me={data.session.user?.id ?? ""}
      {link}
    />
  {:else if data.items.length === 0}
    <!-- F11: compact empty state with the next action instead of a loose
         sentence: the way out of an empty table is the workbench that
         fills it. -->
    <div
      class="flex flex-col gap-3 rounded-lg border border-dashed p-4 sm:flex-row sm:items-center sm:justify-between"
    >
      <p class="text-sm text-muted-foreground">
        Nothing saved yet. Generate a diagram and press <strong>Save</strong>.
      </p>
      <Button size="sm" variant="outline" class="shrink-0" href="/generate"
        >Go to Generate</Button
      >
    </div>
  {:else}
    <TableScrollWrapper label="Saved generations">
      <!-- table-fixed + stepped min-width: the trailing Feedback/Actions
           columns then sit at the same x as in the evaluations table below
           (their position depends only on the table width and the two fixed
           trailing widths), and the wrapper scrolls instead of squeezing.
           The min-width steps track the columns that appear at md (Model)
           and lg (Source item) so the flexible column keeps ~10rem of room
           at every width instead of forcing a 71rem table on phones. -->
      <Table.Root
        class="table-fixed min-w-[50rem] md:min-w-[60rem] lg:min-w-[71rem]"
      >
        <Table.Header>
          <Table.Row>
            <Table.Head>
              <a
                href={sortLink("title")}
                class="inline-flex items-center gap-1"
                data-sveltekit-noscroll
              >
                Title {@render sortIcon("title")}
              </a>
            </Table.Head>
            <Table.Head class="hidden w-40 md:table-cell">Model</Table.Head>
            <Table.Head class="hidden w-44 lg:table-cell">
              Source item
            </Table.Head>
            <Table.Head class="w-44">
              <a
                href={sortLink("date")}
                class="inline-flex items-center gap-1"
                data-sveltekit-noscroll
              >
                Date {@render sortIcon("date")}
              </a>
            </Table.Head>
            <Table.Head class="w-20">Feedback</Table.Head>
            <!-- pr-[18px]: 8px cell padding + 10px sm-button padding, so the
                 header text lines up with the Open button's label edge. -->
            <Table.Head class="w-96 text-right pr-[18px]">Actions</Table.Head>
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {#each data.items as item (item.id)}
            <Table.Row>
              <Table.Cell class="truncate font-medium" title={item.name}
                >{item.name}</Table.Cell
              >
              <Table.Cell
                class="hidden truncate font-mono text-xs md:table-cell"
                >{item.model}</Table.Cell
              >
              <Table.Cell
                class="hidden truncate font-mono text-xs lg:table-cell"
                title={item.source_item_id ?? undefined}
                >{item.source_item_id ?? "–"}</Table.Cell
              >
              <Table.Cell
                class="text-xs"
                title={formatDateTime(item.created_at, true)}
                >{formatDateTime(item.created_at)}</Table.Cell
              >
              <Table.Cell>
                <FeedbackButton
                  compact
                  session={data.session}
                  targetType="generation"
                  targetId={item.id}
                />
              </Table.Cell>
              <Table.Cell class="text-right whitespace-nowrap">
                <Button
                  size="sm"
                  variant="ghost"
                  class="h-8 gap-1"
                  aria-label="Open {item.name}"
                  onclick={() => openGeneration(item)}
                >
                  <FolderOpenIcon class="size-4" /><span
                    class="hidden sm:inline">Open</span
                  >
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  class="h-8 gap-1"
                  aria-label="Preview {item.name}"
                  onclick={() => view(item)}
                >
                  <EyeIcon class="size-4" /><span class="hidden sm:inline"
                    >Preview</span
                  >
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  class="h-8 gap-1"
                  aria-label="Evaluate {item.name}"
                  onclick={() => evaluate(item)}
                >
                  <ScaleIcon class="size-4" /><span class="hidden sm:inline"
                    >Evaluate</span
                  >
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  class="size-8"
                  aria-label="Rename {item.name}"
                  onclick={() => {
                    renameTarget = item;
                    renameValue = item.name;
                  }}
                >
                  <PencilIcon class="size-4" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  class="size-8 text-destructive"
                  aria-label="Delete {item.name}"
                  onclick={() => (deleteTarget = item)}
                >
                  <Trash2Icon class="size-4" />
                </Button>
              </Table.Cell>
            </Table.Row>
          {/each}
        </Table.Body>
      </Table.Root>
    </TableScrollWrapper>
    <PaginationBar
      page={data.page}
      size={data.size}
      total={data.total}
      pageParam="page"
      {link}
      label="Saved generations pagination"
    />
  {/if}

  <div class="mt-4 flex items-baseline gap-3">
    <h2 class="text-base font-semibold">
      {data.isAdmin ? "All saved evaluations" : "My saved evaluations"}
    </h2>
    {#if !data.pending}<span class="text-xs text-muted-foreground"
        >{data.isAdmin ? data.adminEvaluationsTotal : data.evaluationsTotal} saved</span
      >{/if}
  </div>

  {#if !data.pending}
    {#if data.isAdmin}
      <!-- D9: the admin's union table — everyone's saved evaluations plus
           rated-but-unsaved feedback rows (Open reopens them in /evaluate). -->
      <AdminEvaluationsTable
        items={data.adminEvaluations ?? []}
        total={data.adminEvaluationsTotal}
        page={data.evPage}
        size={data.size}
        me={data.session.user?.id ?? ""}
        {link}
      />
    {:else if data.evaluations.length === 0}
      <div
        class="flex flex-col gap-3 rounded-lg border border-dashed p-4 sm:flex-row sm:items-center sm:justify-between"
      >
        <p class="text-sm text-muted-foreground">
          Nothing saved yet. Evaluate a diagram and press <strong>Save</strong>.
        </p>
        <Button size="sm" variant="outline" class="shrink-0" href="/evaluate"
          >Go to Evaluate</Button
        >
      </div>
    {:else}
      <TableScrollWrapper label="Saved evaluations">
        <!-- Same table-fixed skeleton as the generations table above: the
             Feedback column lines up with it (identical trailing widths and
             min-width). Metrics stays visible at every width — the table
             scrolls anyway, and it is the flexible column here. -->
        <Table.Root
          class="table-fixed min-w-[50rem] md:min-w-[60rem] lg:min-w-[71rem]"
        >
          <Table.Header>
            <Table.Row>
              <Table.Head class="w-44">Date</Table.Head>
              <Table.Head>Metrics</Table.Head>
              <Table.Head class="hidden w-44 lg:table-cell">
                Source item
              </Table.Head>
              <Table.Head class="w-20">Feedback</Table.Head>
              <!-- pr-[18px]: 8px cell padding + 10px sm-button padding, so the
                 header text lines up with the Open button's label edge. -->
              <Table.Head class="w-96 text-right pr-[18px]">Actions</Table.Head>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {#each data.evaluations as item (item.id)}
              <Table.Row>
                <Table.Cell
                  class="text-xs"
                  title={formatDateTime(item.created_at, true)}
                  >{formatDateTime(item.created_at)}</Table.Cell
                >
                <Table.Cell
                  class="truncate text-xs"
                  title={item.metrics?.join(", ")}
                  >{item.metrics?.join(", ") || "–"}</Table.Cell
                >
                <Table.Cell
                  class="hidden truncate font-mono text-xs lg:table-cell"
                  title={item.source_item_id ?? undefined}
                  >{item.source_item_id ?? "–"}</Table.Cell
                >
                <Table.Cell>
                  <FeedbackButton
                    compact
                    session={data.session}
                    targetType="evaluation"
                    targetId={item.id}
                  />
                </Table.Cell>
                <Table.Cell class="text-right whitespace-nowrap">
                  <Button
                    size="sm"
                    variant="ghost"
                    class="h-8 gap-1"
                    aria-label="Open evaluation from {formatDateTime(
                      item.created_at,
                      true,
                    )}"
                    onclick={() => openEvaluation(item)}
                  >
                    <FolderOpenIcon class="size-4" /><span
                      class="hidden sm:inline">Open</span
                    >
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    class="h-8 gap-1"
                    aria-label="Preview evaluation from {formatDateTime(
                      item.created_at,
                      true,
                    )}"
                    onclick={() => viewEvaluation(item)}
                  >
                    <EyeIcon class="size-4" /><span class="hidden sm:inline"
                      >Preview</span
                    >
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    class="size-8 text-destructive"
                    aria-label="Delete evaluation from {formatDateTime(
                      item.created_at,
                      true,
                    )}"
                    onclick={() => (evDeleteTarget = item)}
                  >
                    <Trash2Icon class="size-4" />
                  </Button>
                </Table.Cell>
              </Table.Row>
            {/each}
          </Table.Body>
        </Table.Root>
      </TableScrollWrapper>
      <PaginationBar
        page={data.evPage}
        size={data.size}
        total={data.evaluationsTotal}
        pageParam="evPage"
        {link}
        label="Saved evaluations pagination"
      />
    {/if}
  {/if}

  {#if data.isAdmin && !data.pending}
    <!-- D10: rated searches exist only as feedback rows; View reopens the
         search in /search's snapshot view (D3). -->
    <div class="mt-4 flex items-baseline gap-3">
      <h2 class="text-base font-semibold">Rated searches</h2>
      <span class="text-xs text-muted-foreground"
        >{data.searchFeedbackTotal} rated</span
      >
    </div>
    <AdminSearchTable
      items={data.searchFeedback ?? []}
      total={data.searchFeedbackTotal}
      page={data.searchPage}
      size={data.size}
      {link}
    />
  {/if}
</div>

<ItemViewerDialog
  bind:open={viewerOpen}
  title={viewerName}
  subtitle={viewerRecord
    ? `${viewerRecord.config.model.model}${viewerRecord.config.source_item_id ? ` · source ${viewerRecord.config.source_item_id}` : ""}`
    : undefined}
  specification={viewerRecord?.config.specification ?? ""}
  diagrams={viewerRecord?.diagram
    ? [
        {
          id: "generated",
          label: "Generated diagram",
          content: viewerRecord.diagram,
        },
      ]
    : []}
  loading={viewerLoading}
  error={viewerError}
/>

<Dialog.Root
  open={Boolean(renameTarget)}
  onOpenChange={(o) => !o && (renameTarget = null)}
>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header><Dialog.Title>Rename</Dialog.Title></Dialog.Header>
    <form class="grid gap-3" onsubmit={rename}>
      <Input
        bind:value={renameValue}
        required
        maxlength={200}
        aria-label="Name"
      />
      <Dialog.Footer
        ><Button type="submit" disabled={!renameValue.trim()}>Save</Button
        ></Dialog.Footer
      >
    </form>
  </Dialog.Content>
</Dialog.Root>

<Dialog.Root
  open={Boolean(deleteTarget)}
  onOpenChange={(o) => !o && (deleteTarget = null)}
>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>Delete “{deleteTarget?.name}”?</Dialog.Title>
      <Dialog.Description
        >Linked evaluations and feedback are kept but unlinked.</Dialog.Description
      >
    </Dialog.Header>
    <Dialog.Footer>
      <Button variant="outline" onclick={() => (deleteTarget = null)}
        >Cancel</Button
      >
      <Button variant="destructive" onclick={remove}>Delete</Button>
    </Dialog.Footer>
  </Dialog.Content>
</Dialog.Root>

<Dialog.Root
  open={evViewerOpen}
  onOpenChange={(o) => !o && (evViewerOpen = false)}
>
  <Dialog.Content class="max-h-[85dvh] overflow-y-auto sm:max-w-3xl">
    <Dialog.Header>
      <Dialog.Title>Saved evaluation</Dialog.Title>
      <Dialog.Description>
        {evViewer
          ? formatDateTime(evViewer.created_at) +
            (evViewer.generation_id ? " · linked to a saved generation" : "")
          : ""}
      </Dialog.Description>
    </Dialog.Header>
    {#if evViewerLoading}
      <p class="text-sm text-muted-foreground">Loading…</p>
    {:else if evViewerError}
      <p class="text-sm text-destructive" role="alert">{evViewerError}</p>
    {:else if evViewer}
      {#if evViewer.report.request.specification}
        <p
          class="mb-3 rounded-md border bg-muted/40 px-3 py-2 text-sm whitespace-pre-wrap"
        >
          {evViewer.report.request.specification}
        </p>
      {/if}
      <MetricReport report={evViewer.report} metrics={null} />
    {/if}
  </Dialog.Content>
</Dialog.Root>

<Dialog.Root
  open={Boolean(evDeleteTarget)}
  onOpenChange={(o) => !o && (evDeleteTarget = null)}
>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>Delete this evaluation?</Dialog.Title>
      <Dialog.Description
        >Linked feedback is kept but unlinked.</Dialog.Description
      >
    </Dialog.Header>
    <Dialog.Footer>
      <Button variant="outline" onclick={() => (evDeleteTarget = null)}
        >Cancel</Button
      >
      <Button variant="destructive" onclick={removeEvaluation}>Delete</Button>
    </Dialog.Footer>
  </Dialog.Content>
</Dialog.Root>
