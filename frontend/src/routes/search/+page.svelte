<script lang="ts">
  import { goto } from "$app/navigation";
  import { page } from "$app/state";
  import { untrack } from "svelte";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Select from "$lib/components/ui/select/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import * as ToggleGroup from "$lib/components/ui/toggle-group/index.js";
  import ConfigPanel from "$lib/components/config/ConfigPanel.svelte";
  import SearchConfigForm from "$lib/components/config/SearchConfigForm.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import ItemViewerDialog from "$lib/components/items/ItemViewerDialog.svelte";
  import { api, unwrap, getItem } from "$lib/api/client";
  import { setEvaluateHandoff } from "$lib/stores/handoff";
  import { safeSnippet } from "$lib/snippet";
  import { datasetTitle } from "$lib/datasets";
  import { uniqueId } from "$lib/id";
  import type {
    ItemDetail,
    QueryType,
    SearchHit,
    SearchMode,
    SearchPage,
    SearchTarget,
  } from "$lib/api/schema";
  import SearchIcon from "@lucide/svelte/icons/search";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import ChevronLeftIcon from "@lucide/svelte/icons/chevron-left";
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";
  import ScaleIcon from "@lucide/svelte/icons/scale";

  let { data } = $props();

  const PAGE_SIZE = 10;
  const params = untrack(() => page.url.searchParams);
  // Bumped when the defaults change, so browsers pick up the new defaults once.
  const CONFIG_KEY = "compogen.search.config.v1";

  /**
   * Saved dataset filter (S1). Unknown dataset names invalidate the whole
   * selection (falls back to "all") — mirrors how a missing model resets the
   * generate config. The mode is deliberately not saved: it follows Find/By
   * through the URL like the other per-search inputs.
   */
  function loadSavedDatasets(): string[] | null {
    try {
      const raw = localStorage.getItem(CONFIG_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as { datasets?: unknown };
      if (!Array.isArray(parsed.datasets)) return null;
      const names = new Set(data.datasets.map((d) => d.name));
      return parsed.datasets.every((n) => typeof n === "string" && names.has(n))
        ? (parsed.datasets as string[])
        : null;
    } catch {
      return null;
    }
  }

  const savedDatasets = loadSavedDatasets();

  let target = $state<SearchTarget>(
    params.get("target") === "diagrams" ? "diagrams" : "specifications",
  );
  let queryType = $state<QueryType>(
    params.get("by") === "diagram" ? "diagram" : "text",
  );
  let mode = $state<SearchMode | null>(
    (params.get("mode") as SearchMode) || null,
  );
  let query = $state(params.get("q") ?? "");
  let datasets = $state<string[] | null>(
    // URL wins: an absent param falls back to the saved filter;
    // `datasets=` (empty) is an explicit "none".
    params.get("datasets") === null
      ? savedDatasets
      : params.get("datasets") === ""
        ? []
        : (params.get("datasets") as string).split(","),
  );
  let result = $state<SearchPage | null>(null);
  let loading = $state(false);
  let panelOpen = $state(false);
  /** Context of the executed search; per-hit feedback snapshots are built from it. */
  let searchContext = $state<Record<string, unknown> | null>(null);
  let error = $state("");

  const rule = $derived(
    data.capabilities?.search_modes.find(
      (r) => r.target === target && r.query_type === queryType,
    ),
  );
  const modes = $derived(rule?.modes ?? []);
  /** Search is meaningless (and disabled) with an explicit empty selection. */
  const noDatasetsSelected = $derived(
    datasets !== null && datasets.length === 0,
  );
  /** `null` = all datasets is the default (C3). */
  const isDefaultDatasets = $derived(datasets === null);

  function restoreDefaults() {
    datasets = null;
  }
  const effectiveMode = $derived(
    mode && modes.includes(mode) ? mode : (rule?.default ?? null),
  );
  const totalPages = $derived(
    result ? Math.max(1, Math.ceil(result.total / result.page_size)) : 1,
  );

  // Viewer
  let viewerOpen = $state(false);
  let viewerItem = $state<ItemDetail | null>(null);
  let viewerLoading = $state(false);
  let viewerError = $state("");
  let viewerSelected = $state<string | undefined>(undefined);

  async function search(pageNumber = 1) {
    if (!query.trim() || noDatasetsSelected) return;
    loading = true;
    error = "";
    try {
      result = unwrap(
        await api.POST("/v1/search", {
          body: {
            query,
            target,
            query_type: queryType,
            mode: effectiveMode,
            datasets,
            exclude_item_ids: [],
            page: pageNumber,
            page_size: PAGE_SIZE,
            with_snippets: true,
          },
        }),
      );
      searchContext = {
        // uniqueId, not crypto.randomUUID: the latter is unavailable on
        // plain-HTTP origins that are not localhost.
        id: uniqueId(),
        query: query.slice(0, 2000),
        query_truncated: query.length > 2000,
        target,
        query_type: queryType,
        mode: result.mode,
        datasets,
        page: result.page,
      };
      // eslint-disable-next-line svelte/prefer-svelte-reactivity -- local, not reactive state
      const url = new URL(page.url);
      url.search = new URLSearchParams({
        q: query.length < 1500 ? query : "",
        target,
        by: queryType,
        ...(effectiveMode ? { mode: effectiveMode } : {}),
        ...(datasets ? { datasets: datasets.join(",") } : {}),
      }).toString();
      void goto(url, { replaceState: true, keepFocus: true, noScroll: true });
    } catch (e) {
      error = (e as Error).message;
      result = null;
    } finally {
      loading = false;
    }
  }

  // Run the search from a shared URL once.
  let initialSearch = false;
  $effect(() => {
    if (!initialSearch && query.trim() && untrack(() => params.get("q"))) {
      initialSearch = true;
      void search(1);
    }
  });

  // Persist the dataset filter like the generate config.
  $effect(() => {
    try {
      localStorage.setItem(CONFIG_KEY, JSON.stringify({ datasets }));
    } catch {
      /* storage unavailable */
    }
  });

  async function openHit(hit: SearchHit) {
    viewerOpen = true;
    viewerLoading = true;
    viewerError = "";
    viewerItem = null;
    viewerSelected =
      hit.kind === "diagram"
        ? (hit.diagram_id ?? hit.id.split("/")[1])
        : undefined;
    try {
      viewerItem = await getItem(hit.item_id);
    } catch (e) {
      viewerError = (e as Error).message;
    } finally {
      viewerLoading = false;
    }
  }

  function hitSnapshot(hit: SearchHit, index: number) {
    return {
      ...searchContext,
      hit_id: hit.id,
      rank:
        ((result?.page ?? 1) - 1) * (result?.page_size ?? PAGE_SIZE) +
        index +
        1,
      score: hit.score,
    };
  }

  function evaluateItem() {
    if (!viewerItem) return;
    const diagram =
      viewerItem.diagrams.find((d) => d.diagram_id === viewerSelected) ??
      viewerItem.diagrams[0];
    setEvaluateHandoff({
      specification: viewerItem.specification,
      candidate: diagram?.content ?? "",
      sourceItemId: viewerItem.item_id,
      generationId: null,
    });
    void goto("/evaluate?from=search");
  }

  function onKeydown(event: KeyboardEvent) {
    if (
      event.key === "Enter" &&
      (event.ctrlKey || event.metaKey || queryType === "text") &&
      !event.shiftKey
    ) {
      event.preventDefault();
      void search(1);
    }
  }
</script>

<svelte:head><title>Search · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <!-- Toolbar -->
    <div class="flex flex-wrap items-center gap-2 border-b px-3 py-2 md:px-5">
      <h1 class="text-base font-semibold">Search</h1>
      <div class="ml-auto flex items-center gap-2">
        <Button
          size="icon"
          variant={panelOpen ? "secondary" : "ghost"}
          class="size-8"
          aria-label="Toggle configuration panel"
          aria-pressed={panelOpen}
          onclick={() => (panelOpen = !panelOpen)}
        >
          <SlidersIcon class="size-4" />
        </Button>
      </div>
    </div>

    <div
      class="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-4 px-3 py-4 md:px-6"
    >
      {#if data.catalogErrors.length}
        <Alert.Root variant="destructive">
          <Alert.Title>Backend not available</Alert.Title>
          <Alert.Description>{data.catalogErrors.join(" ")}</Alert.Description>
        </Alert.Root>
      {/if}

      <form
        class="grid gap-3 rounded-lg border p-3 md:p-4"
        onsubmit={(e) => {
          e.preventDefault();
          void search(1);
        }}
      >
        <div class="flex flex-wrap items-end gap-x-6 gap-y-3">
          <div class="grid gap-1.5">
            <span class="text-xs font-medium text-muted-foreground">Find</span>
            <ToggleGroup.Root
              type="single"
              variant="outline"
              size="sm"
              value={target}
              onValueChange={(v) => v && (target = v as SearchTarget)}
              aria-label="Search target"
            >
              <ToggleGroup.Item value="specifications"
                >Specifications</ToggleGroup.Item
              >
              <ToggleGroup.Item value="diagrams">Diagrams</ToggleGroup.Item>
            </ToggleGroup.Root>
          </div>
          <div class="grid gap-1.5">
            <span class="text-xs font-medium text-muted-foreground">By</span>
            <ToggleGroup.Root
              type="single"
              variant="outline"
              size="sm"
              value={queryType}
              onValueChange={(v) => v && (queryType = v as QueryType)}
              aria-label="Query type"
            >
              <ToggleGroup.Item value="text">Text</ToggleGroup.Item>
              <ToggleGroup.Item value="diagram">Diagram</ToggleGroup.Item>
            </ToggleGroup.Root>
          </div>
          <div class="grid gap-1.5">
            <Label for="search-mode" class="text-xs text-muted-foreground"
              >Mode</Label
            >
            <Select.Root
              type="single"
              value={effectiveMode ?? ""}
              onValueChange={(v) => (mode = v as SearchMode)}
              disabled={modes.length <= 1}
            >
              <Select.Trigger id="search-mode" size="sm" class="w-32"
                >{effectiveMode ?? "–"}</Select.Trigger
              >
              <Select.Content>
                {#each modes as m (m)}
                  <Select.Item value={m} label={m}>{m}</Select.Item>
                {/each}
              </Select.Content>
            </Select.Root>
          </div>
        </div>
        <div class="flex flex-col gap-2 sm:flex-row sm:items-start">
          <Textarea
            bind:value={query}
            onkeydown={onKeydown}
            rows={queryType === "diagram" ? 6 : 2}
            aria-label="Query"
            placeholder={queryType === "text"
              ? target === "specifications"
                ? "e.g. online shop with recommendations and payment"
                : "Describe the architecture you are looking for"
              : "@startuml\n[Web Client] --( Order_I\n[Order Manager] -- Order_I\n@enduml"}
            class="min-h-10 flex-1 resize-y {queryType === 'diagram'
              ? 'font-mono text-xs'
              : 'text-sm'}"
          />
          <Button
            type="submit"
            class="gap-1.5"
            disabled={!query.trim() || loading || noDatasetsSelected}
          >
            <SearchIcon class="size-4" /> Search
          </Button>
        </div>
      </form>

      {#if error}
        <Alert.Root variant="destructive">
          <Alert.Title>Search failed</Alert.Title>
          <Alert.Description>{error}</Alert.Description>
        </Alert.Root>
      {/if}

      {#if loading}
        <div class="grid gap-2">
          {#each [0, 1, 2, 3] as i (i)}<Skeleton class="h-16" />{/each}
        </div>
      {:else if result}
        <div
          class="flex items-center justify-between text-xs text-muted-foreground"
        >
          <span>
            {result.total} result{result.total === 1 ? "" : "s"} · {result.mode}
            {#if result.index_version}· index {result.index_version}{/if}
            {#if result.embedding_model}· {result.embedding_model}{/if}
          </span>
          <span>Page {result.page} of {totalPages}</span>
        </div>
        {#each result.warnings ?? [] as warning, i (i)}
          <p class="text-xs text-amber-700 dark:text-amber-400">{warning}</p>
        {/each}
        {#if result.hits.length === 0}
          <p class="text-sm text-muted-foreground">No results.</p>
        {:else}
          <ol
            class="grid gap-2"
            start={(result.page - 1) * result.page_size + 1}
          >
            {#each result.hits as hit, i (hit.id)}
              <li class="relative">
                <button
                  type="button"
                  class="grid w-full gap-1 rounded-lg border p-3 pr-28 text-left transition-colors hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  onclick={() => openHit(hit)}
                >
                  <span class="flex items-start justify-between gap-3">
                    <span class="min-w-0">
                      <span class="font-medium">{hit.title}</span>
                      <span class="ml-2 inline-flex gap-1 align-middle">
                        <Badge variant="outline" class="text-[10px]"
                          >{datasetTitle(hit.dataset)}</Badge
                        >
                        {#if (hit.alternatives?.length ?? 0) > 1}
                          <Badge variant="secondary" class="text-[10px]"
                            >{hit.alternatives?.length} diagrams</Badge
                          >
                        {/if}
                      </span>
                    </span>
                    <span
                      class="shrink-0 text-sm text-muted-foreground"
                      title="Similarity score"
                    >
                      score
                      <span class="font-mono text-foreground tabular-nums"
                        >{hit.score.toFixed(3)}</span
                      >
                    </span>
                  </span>
                  {#if hit.snippet}
                    <span
                      class="line-clamp-3 text-sm text-muted-foreground [&_mark]:rounded-sm [&_mark]:bg-yellow-200/70 [&_mark]:px-0.5 [&_mark]:text-foreground dark:[&_mark]:bg-yellow-700/60"
                    >
                      <!-- Escaped by safeSnippet: only <mark> highlights survive. -->
                      <!-- eslint-disable-next-line svelte/no-at-html-tags -->
                      {@html safeSnippet(hit.snippet)}
                    </span>
                  {/if}
                </button>
                <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
                <div
                  class="absolute top-2 right-2"
                  onclick={(e) => e.stopPropagation()}
                >
                  {#key searchContext?.id}
                    <FeedbackButton
                      compact
                      session={data.session}
                      targetType="search"
                      targetId={hit.id}
                      snapshot={hitSnapshot(hit, i)}
                    />
                  {/key}
                </div>
              </li>
            {/each}
          </ol>
          {#if totalPages > 1}
            <nav
              class="flex items-center justify-center gap-2"
              aria-label="Pagination"
            >
              <Button
                variant="outline"
                size="sm"
                disabled={result.page <= 1}
                onclick={() => search(result!.page - 1)}
              >
                <ChevronLeftIcon class="size-4" /> Previous
              </Button>
              <span class="text-sm tabular-nums"
                >{result.page} / {totalPages}</span
              >
              <Button
                variant="outline"
                size="sm"
                disabled={result.page >= totalPages}
                onclick={() => search(result!.page + 1)}
              >
                Next <ChevronRightIcon class="size-4" />
              </Button>
            </nav>
          {/if}
        {/if}
      {:else}
        <p class="text-sm text-muted-foreground">
          Search the dataset specifications and their expert diagrams, by text
          or by diagram (cross-modal).
        </p>
      {/if}
    </div>
  </div>

  <ConfigPanel bind:open={panelOpen} title="Search settings">
    <SearchConfigForm datasets={data.datasets} bind:selection={datasets} />
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultDatasets}
        onclick={restoreDefaults}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>

<ItemViewerDialog
  bind:open={viewerOpen}
  bind:selected={viewerSelected}
  title={viewerItem?.title ?? "Loading…"}
  subtitle={viewerItem
    ? `${viewerItem.item_id} · ${datasetTitle(viewerItem.dataset)}`
    : undefined}
  specification={viewerItem?.specification ?? ""}
  diagrams={(viewerItem?.diagrams ?? []).map((d) => ({
    id: d.diagram_id,
    label: d.diagram_id,
    content: d.content,
  }))}
  loading={viewerLoading}
  error={viewerError}
>
  {#snippet actions()}
    <Button size="sm" variant="outline" class="gap-1.5" onclick={evaluateItem}>
      <ScaleIcon class="size-4" /> Open in Evaluate
    </Button>
  {/snippet}
</ItemViewerDialog>
