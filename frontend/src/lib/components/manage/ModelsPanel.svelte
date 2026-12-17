<script lang="ts">
  import { enhance } from "$app/forms";
  import { invalidateAll } from "$app/navigation";
  import type { SubmitFunction } from "@sveltejs/kit";
  import { toast } from "svelte-sonner";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import { Switch } from "$lib/components/ui/switch/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import * as Table from "$lib/components/ui/table/index.js";
  import * as DropdownMenu from "$lib/components/ui/dropdown-menu/index.js";
  import { formatTime } from "$lib/datetime";
  import TableScrollWrapper from "$lib/components/data/TableScrollWrapper.svelte";
  import ModelEditDialog from "./ModelEditDialog.svelte";
  import SearchIcon from "@lucide/svelte/icons/search";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import PlayIcon from "@lucide/svelte/icons/play";
  import type {
    AdminModelsResponse,
    ModelCapabilities,
    ProbeRunStatus,
  } from "$lib/api/schema";
  import { modelDisplayName } from "$lib/config/constraints";

  let {
    models,
    modelsError,
  }: {
    models: AdminModelsResponse | null;
    modelsError: string | null;
  } = $props();

  let filter = $state("");
  let editing = $state<ModelCapabilities | null>(null);
  /** The discovery-excluded ids (served by the endpoint, never catalogued) behind the toggle. */
  let showExcluded = $state(false);
  let forms: Record<string, HTMLFormElement> = {};
  /** Optimistic visibility flips: the server state wins once the action reloads (or snaps back on failure). */
  let visibility = $state<Record<string, boolean>>({});

  const running = $derived((models?.probe?.state ?? null) === "running");
  /** Class order of the llama-swap Models list; anything else sorts last. */
  const CATEGORY_ORDER = [
    "Chat",
    "Image",
    "Video",
    "Audio",
    "Embeddings",
    "Rerank",
    "Decisions",
  ];
  const classRank = (c: string | null | undefined) => {
    const i = CATEGORY_ORDER.indexOf(c ?? "");
    return i === -1 ? CATEGORY_ORDER.length : i;
  };
  const rows = $derived(
    (models?.models ?? [])
      .filter((m) => {
        const q = filter.trim().toLowerCase();
        return (
          !q ||
          m.model.toLowerCase().includes(q) ||
          m.name.toLowerCase().includes(q) ||
          (m.display_name ?? "").toLowerCase().includes(q) ||
          m.group.toLowerCase().includes(q) ||
          (m.category ?? "").toLowerCase().includes(q)
        );
      })
      // group the table by class (embeddings apart from chat models, ...), keeping the
      // endpoint order inside a section
      .sort((a, b) => classRank(a.category) - classRank(b.category)),
  );
  /** Per-class row counts and whether the sections deserve their header rows. */
  const sectionCounts = $derived.by(() => {
    const counts: Record<string, number> = {};
    for (const m of rows)
      counts[m.category ?? ""] = (counts[m.category ?? ""] ?? 0) + 1;
    return counts;
  });
  const showSectionHeaders = $derived(Object.keys(sectionCounts).length > 1);
  const hiddenCount = $derived(
    (models?.models ?? []).filter((m) => m.visible === false).length,
  );
  /** Visible, non-embedding models whose capabilities were never tested. */
  const unverifiedCount = $derived(
    (models?.models ?? []).filter(
      (m) => m.visible !== false && !m.embedding && m.unverified,
    ).length,
  );
  /** The discovery-excluded ids, grouped by the llama-swap UI class label (same order as its list). */
  const excludedGroups = $derived.by(() => {
    const order = [
      "Chat",
      "Image",
      "Video",
      "Audio",
      "Embeddings",
      "Rerank",
      "Decisions",
    ];
    const cats = models?.status?.excluded_categories ?? {};
    const buckets: Record<string, string[]> = {};
    for (const id of models?.status?.excluded_models ?? []) {
      const label = cats[id] ?? "Other";
      (buckets[label] ??= []).push(id);
    }
    return Object.entries(buckets).sort(
      ([a], [b]) =>
        (order.indexOf(a) === -1 ? 99 : order.indexOf(a)) -
        (order.indexOf(b) === -1 ? 99 : order.indexOf(b)),
    );
  });

  /** Shows the action result as a toast and refreshes the table (same pattern as the Users tab). */
  const notify: SubmitFunction = () => {
    return async ({ result, update }) => {
      if (result.type === "success")
        toast.success(String(result.data?.message ?? "Done."));
      else if (result.type === "failure")
        toast.error(String(result.data?.error ?? "Failed."));
      else if (result.type === "error")
        toast.error(result.error?.message ?? "Failed.");
      editing = null;
      visibility = {};
      await update({ reset: true });
    };
  };

  function isVisible(m: ModelCapabilities) {
    return visibility[m.model] ?? m.visible !== false;
  }

  function toggleVisibility(m: ModelCapabilities, visible: boolean) {
    visibility[m.model] = visible;
    const form = forms.modelVisibility;
    (form.elements.namedItem("model") as HTMLInputElement).value = m.model;
    (form.elements.namedItem("visible") as HTMLInputElement).value =
      String(visible);
    form.requestSubmit();
  }

  function submitProbe(all: boolean) {
    const form = forms.modelProbe;
    (form.elements.namedItem("all") as HTMLInputElement).value = String(all);
    form.requestSubmit();
  }

  /** Polls the run while it is going; the finish reloads the catalog (probe results persist). */
  $effect(() => {
    if (!running) return;
    const timer = setInterval(async () => {
      const response = await fetch("/api/v1/admin/models/probe")
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
      const status = response as ProbeRunStatus | null;
      if (status && status.state !== "running") {
        if (status.error)
          toast.error(`Capability check failed: ${status.error}`);
        else
          toast.success(
            status.note ??
              `Capability check finished: ${status.results?.length ?? 0} model(s) verified.`,
          );
        await invalidateAll();
      }
    }, 4000);
    return () => clearInterval(timer);
  });

  function fmtContext(n: number | null | undefined): string {
    if (n == null) return "–";
    if (n >= 1024 && n % 1024 === 0) return `${n / 1024}K`;
    return n.toLocaleString();
  }

  function fmtTime(date: string | null | undefined): string {
    return formatTime(date);
  }

  /** Capability chips in the compact mono style of the picker's selector chips. */
  const chips =
    "rounded border px-1 py-px font-mono text-[10px] tracking-wide text-muted-foreground uppercase";
</script>

<!-- Hidden forms driven by the table controls (progressively enhanced form actions). -->
<form
  method="POST"
  action="?/modelVisibility"
  use:enhance={notify}
  bind:this={forms.modelVisibility}
  class="hidden"
>
  <input type="hidden" name="model" />
  <input type="hidden" name="visible" />
</form>
<form
  method="POST"
  action="?/modelProbe"
  use:enhance={notify}
  bind:this={forms.modelProbe}
  class="hidden"
>
  <input type="hidden" name="all" value="false" />
</form>

<div class="grid gap-3">
  {#if modelsError}
    <p
      class="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100"
    >
      {modelsError} The model catalog could not be loaded; the rest of this page still
      works.
    </p>
  {/if}

  <!-- Toolbar: catalog status on the left, filter + capability check on the right. -->
  <div
    class="@container/toolbar flex flex-col gap-2 lg:flex-row lg:items-center"
  >
    <p class="text-xs text-muted-foreground">
      {#if models}
        {#if models.status}
          {@const s = models.status}
          Catalog from
          <span class="font-medium text-foreground"
            >{s.source === "endpoint"
              ? "endpoint discovery"
              : "static overlay"}</span
          >
          {#if s.endpoint_configured}
            · endpoint
            {#if s.endpoint_reachable === true}
              <span class="text-emerald-700 dark:text-emerald-400"
                >reachable</span
              >
            {:else if s.endpoint_reachable === false}
              <span class="text-destructive">unreachable</span>
            {:else}
              not checked
            {/if}
            {#if s.fetched_at}· fetched {fmtTime(s.fetched_at)}{/if}
          {/if}
          {#if s.excluded_models?.length}
            ·
            <button
              type="button"
              class="underline decoration-dotted underline-offset-2 hover:text-foreground"
              aria-expanded={showExcluded}
              onclick={() => (showExcluded = !showExcluded)}
            >
              {s.excluded_models.length} excluded from the catalog
            </button>
          {/if}
        {:else}
          Catalog loaded ({models.models.length} models).
        {/if}
        {#if hiddenCount > 0}
          · <span class="font-medium text-foreground">{hiddenCount} hidden</span
          >
          from users
        {/if}
        {#if unverifiedCount > 0}
          · <span class="font-medium text-foreground"
            >{unverifiedCount} unverified</span
          >
        {/if}
        {#if models.status?.message}
          <span class="block">{models.status.message}</span>
        {/if}
      {:else}
        No catalog loaded.
      {/if}
    </p>
    <div
      class="flex flex-wrap items-center gap-2 lg:ml-auto lg:flex-nowrap lg:shrink-0"
    >
      <div class="relative">
        <SearchIcon
          class="text-muted-foreground/70 pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2"
          aria-hidden="true"
        />
        <Input
          type="search"
          bind:value={filter}
          placeholder="Filter models…"
          aria-label="Filter models"
          class="h-8 w-full pl-8 sm:w-52"
        />
      </div>
      {#if running}
        <span
          class="text-muted-foreground inline-flex h-8 items-center gap-1.5 text-xs"
          role="status"
        >
          <LoaderIcon class="size-3.5 animate-spin" aria-hidden="true" />
          Checking capabilities…
        </span>
      {:else}
        <DropdownMenu.Root>
          <DropdownMenu.Trigger>
            {#snippet child({ props })}
              <Button {...props} size="sm" class="h-8">
                <PlayIcon class="size-3.5" aria-hidden="true" />
                Capability check
              </Button>
            {/snippet}
          </DropdownMenu.Trigger>
          <DropdownMenu.Content align="end" class="w-72">
            <DropdownMenu.Item
              disabled={unverifiedCount === 0}
              onclick={() => submitProbe(false)}
            >
              <span class="grid gap-0.5">
                Check models with missing info
                <span class="text-xs text-muted-foreground">
                  {unverifiedCount === 0
                    ? "Every active model is verified."
                    : `${unverifiedCount} visible model(s) not verified yet.`}
                </span>
              </span>
            </DropdownMenu.Item>
            <DropdownMenu.Item onclick={() => submitProbe(true)}>
              <span class="grid gap-0.5">
                Re-check all active models
                <span class="text-xs text-muted-foreground">
                  Probes every visible llama.cpp model against the endpoint.
                </span>
              </span>
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Root>
      {/if}
    </div>
  </div>

  <!-- The endpoint's models kept out of the catalog, grouped the way the llama-swap UI groups them. -->
  {#if showExcluded && excludedGroups.length}
    <div class="grid gap-2 rounded-md border bg-muted/40 p-3 text-xs">
      <p class="text-muted-foreground">
        Served by the endpoint but not part of this tool's catalog (not text
        models for it). Grouped like the llama-swap Models list:
      </p>
      {#each excludedGroups as [label, ids] (label)}
        <div class="flex flex-wrap items-baseline gap-x-3">
          <span class="w-24 shrink-0 font-medium text-foreground">{label}</span>
          <span class="font-mono text-muted-foreground">{ids.join(", ")}</span>
        </div>
      {/each}
    </div>
  {/if}

  <!-- Last run summary (until the next one starts). -->
  {#if models?.probe && !running}
    {@const run = models.probe}
    <p class="text-xs text-muted-foreground">
      Last capability check {fmtTime(run.finished_at ?? run.started_at)}:
      {#if run.error}
        <span class="text-destructive">{run.error}</span>
      {:else if run.note}
        {run.note}
      {:else}
        {run.results?.filter((r) => r.status === "verified").length ?? 0}
        verified{#if (run.results?.length ?? 0) > (run.results?.filter((r) => r.status === "verified").length ?? 0)}
          ,
          {run
            .results!.filter((r) => r.status !== "verified")
            .map((r) => `${r.model} (${r.status})`)
            .join(", ")}{/if}
      {/if}
      {#if run.skipped?.length}
        · skipped:
        {run.skipped.map(([m, why]) => `${m} (${why})`).join(", ")}
      {/if}
    </p>
  {/if}

  <TableScrollWrapper label="model catalog">
    <Table.Root>
      <Table.Header>
        <Table.Row>
          <Table.Head>Model</Table.Head>
          <Table.Head class="hidden md:table-cell">Type</Table.Head>
          <Table.Head class="w-16">Visible</Table.Head>
          <Table.Head>Capabilities</Table.Head>
          <Table.Head class="hidden md:table-cell">Context</Table.Head>
          <Table.Head class="hidden lg:table-cell">Host</Table.Head>
          <Table.Head class="hidden lg:table-cell">Group</Table.Head>
          <Table.Head class="hidden lg:table-cell">Status</Table.Head>
          <Table.Head class="text-right">Actions</Table.Head>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {#each rows as m, i (m.model)}
          {#if showSectionHeaders && (i === 0 || rows[i - 1].category !== m.category)}
            <Table.Row class="bg-muted/40">
              <Table.Cell
                colspan={9}
                class="text-muted-foreground py-1.5 text-[11px] font-medium tracking-wide uppercase"
              >
                {m.category ?? "Unclassified"} ({sectionCounts[
                  m.category ?? ""
                ]})
              </Table.Cell>
            </Table.Row>
          {/if}
          <Table.Row>
            <Table.Cell class="max-w-56">
              <div class="flex items-center gap-1.5">
                <span class="truncate font-medium" title={m.name}>
                  {modelDisplayName(m)}
                </span>
              </div>
              <div class="truncate font-mono text-xs text-muted-foreground">
                {m.model}
              </div>
            </Table.Cell>
            <Table.Cell class="hidden md:table-cell">
              {#if m.category}
                <Tooltip.Root>
                  <Tooltip.Trigger
                    ><Badge variant="outline" class="text-[10px]"
                      >{m.category}</Badge
                    ></Tooltip.Trigger
                  >
                  <Tooltip.Content class="max-w-64">
                    Class in the llama-swap Models list (derived from its
                    capability metadata).
                  </Tooltip.Content>
                </Tooltip.Root>
              {:else}
                <span class="text-muted-foreground">—</span>
              {/if}
            </Table.Cell>
            <Table.Cell>
              <Switch
                size="sm"
                checked={isVisible(m)}
                onCheckedChange={(v) => toggleVisibility(m, v)}
                aria-label="{modelDisplayName(m)} visible to users"
              />
            </Table.Cell>
            <Table.Cell>
              <div class="flex max-w-64 flex-wrap items-center gap-1">
                {#if m.embedding}
                  <span class={chips}>embedding</span>
                {:else}
                  {#if m.supports_system_prompt}
                    <span class={chips} title="Supports system prompts"
                      >sys</span
                    >
                  {/if}
                  {#if m.supports_thinking}
                    <span class={chips} title="Supports thinking">think</span>
                  {/if}
                  {#if m.supports_tools}
                    <span class={chips} title="Supports tool calls">tools</span>
                  {/if}
                  {#if m.supports_gcd}
                    <span class={chips} title="Grammar-constrained decoding"
                      >gcd</span
                    >
                  {/if}
                  {#each m.prompt_formats as fmt (fmt)}
                    <span class={chips}>{fmt}</span>
                  {/each}
                {/if}
              </div>
            </Table.Cell>
            <Table.Cell class="hidden text-xs md:table-cell">
              {fmtContext(m.context_size)}
            </Table.Cell>
            <Table.Cell class="hidden text-xs capitalize lg:table-cell">
              {m.model_host}
            </Table.Cell>
            <Table.Cell class="hidden text-xs lg:table-cell"
              >{m.group}</Table.Cell
            >
            <Table.Cell class="hidden lg:table-cell">
              <div class="flex items-center gap-1.5 text-xs">
                <span
                  class="size-1.5 shrink-0 rounded-full {m.available
                    ? 'bg-emerald-500'
                    : 'bg-muted-foreground/50'}"
                  aria-hidden="true"
                ></span>
                {m.available ? "online" : "offline"}
                {#if m.unverified}
                  <Badge
                    variant="outline"
                    class="text-amber-700 dark:text-amber-400">unverified</Badge
                  >
                {/if}
              </div>
            </Table.Cell>
            <Table.Cell class="text-right whitespace-nowrap">
              <Button
                size="sm"
                variant="outline"
                class="h-8"
                onclick={() => (editing = m)}>Edit…</Button
              >
            </Table.Cell>
          </Table.Row>
        {:else}
          <Table.Row>
            <Table.Cell
              colspan={9}
              class="py-6 text-center text-sm text-muted-foreground"
            >
              {filter
                ? `No model matches “${filter}”.`
                : "The catalog is empty."}
            </Table.Cell>
          </Table.Row>
        {/each}
      </Table.Body>
    </Table.Root>
  </TableScrollWrapper>

  <p class="text-xs text-muted-foreground">
    Hidden models stay resolvable for saved configurations; they are only
    dropped from the user-facing pickers. Capability edits are written to the
    catalog file (models.json) and take effect immediately.
  </p>
</div>

<ModelEditDialog bind:model={editing} />
