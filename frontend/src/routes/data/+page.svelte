<script lang="ts">
  import { goto, invalidateAll } from "$app/navigation";
  import { page } from "$app/state";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import * as Table from "$lib/components/ui/table/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import ItemViewerDialog from "$lib/components/items/ItemViewerDialog.svelte";
  import { api, unwrap } from "$lib/api/client";
  import { setEvaluateHandoff } from "$lib/stores/handoff";
  import type { GenerationRecord, GenerationSummary } from "$lib/api/schema";
  import ArrowUpDownIcon from "@lucide/svelte/icons/arrow-up-down";
  import ArrowUpIcon from "@lucide/svelte/icons/arrow-up";
  import ArrowDownIcon from "@lucide/svelte/icons/arrow-down";
  import EyeIcon from "@lucide/svelte/icons/eye";
  import ScaleIcon from "@lucide/svelte/icons/scale";
  import PencilIcon from "@lucide/svelte/icons/pencil";
  import Trash2Icon from "@lucide/svelte/icons/trash-2";
  import { toast } from "svelte-sonner";

  let { data } = $props();

  const totalPages = $derived(
    Math.max(1, Math.ceil(data.total / data.pageSize)),
  );

  let viewerOpen = $state(false);
  let viewerRecord = $state<GenerationRecord | null>(null);
  let viewerName = $state("");
  let viewerLoading = $state(false);
  let viewerError = $state("");

  let renameTarget = $state<GenerationSummary | null>(null);
  let renameValue = $state("");
  let deleteTarget = $state<GenerationSummary | null>(null);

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

<div
  class="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-4 px-3 py-4 md:px-6"
>
  <div class="flex items-baseline justify-between">
    <h1 class="text-base font-semibold">My saved generations</h1>
    {#if !data.pending}<span class="text-xs text-muted-foreground"
        >{data.total} saved</span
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
  {:else if data.items.length === 0}
    <p class="text-sm text-muted-foreground">
      Nothing saved yet. Generate a diagram and press <strong>Save</strong>.
    </p>
  {:else}
    <div class="overflow-x-auto rounded-lg border">
      <Table.Root>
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
            <Table.Head class="hidden md:table-cell">Model</Table.Head>
            <Table.Head class="hidden lg:table-cell">Source item</Table.Head>
            <Table.Head>
              <a
                href={sortLink("date")}
                class="inline-flex items-center gap-1"
                data-sveltekit-noscroll
              >
                Date {@render sortIcon("date")}
              </a>
            </Table.Head>
            <Table.Head class="text-right">Actions</Table.Head>
          </Table.Row>
        </Table.Header>
        <Table.Body>
          {#each data.items as item (item.id)}
            <Table.Row>
              <Table.Cell
                class="max-w-64 truncate font-medium"
                title={item.name}>{item.name}</Table.Cell
              >
              <Table.Cell class="hidden font-mono text-xs md:table-cell"
                >{item.model}</Table.Cell
              >
              <Table.Cell class="hidden font-mono text-xs lg:table-cell"
                >{item.source_item_id ?? "–"}</Table.Cell
              >
              <Table.Cell class="text-xs whitespace-nowrap"
                >{new Date(item.created_at).toLocaleString()}</Table.Cell
              >
              <Table.Cell class="text-right whitespace-nowrap">
                <Button
                  size="sm"
                  variant="ghost"
                  class="h-8 gap-1"
                  onclick={() => view(item)}
                >
                  <EyeIcon class="size-4" /><span class="hidden sm:inline"
                    >View</span
                  >
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  class="h-8 gap-1"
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
    </div>
    {#if totalPages > 1}
      <nav
        class="flex items-center justify-center gap-2"
        aria-label="Pagination"
      >
        <Button
          variant="outline"
          size="sm"
          href={link({ page: data.page - 1 })}
          disabled={data.page <= 1}
        >
          Previous
        </Button>
        <span class="text-sm tabular-nums">{data.page} / {totalPages}</span>
        <Button
          variant="outline"
          size="sm"
          href={link({ page: data.page + 1 })}
          disabled={data.page >= totalPages}
        >
          Next
        </Button>
      </nav>
    {/if}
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
