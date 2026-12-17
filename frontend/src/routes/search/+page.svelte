<script lang="ts">
  import { page } from "$app/state";
  import { onMount, untrack } from "svelte";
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
  import { getSearchState } from "$lib/stores/search.svelte";
  import { takeSearchSnapshotHandoff } from "$lib/stores/handoff";
  import { safeSnippet } from "$lib/snippet";
  import { datasetTitle } from "$lib/datasets";
  import type { QueryType, SearchMode, SearchTarget } from "$lib/api/schema";
  import SearchIcon from "@lucide/svelte/icons/search";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import ChevronLeftIcon from "@lucide/svelte/icons/chevron-left";
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";
  import ScaleIcon from "@lucide/svelte/icons/scale";

  let { data } = $props();

  const searchState = getSearchState();
  const params = untrack(() => page.url.searchParams);

  // One-shot: seeds the inputs from the URL (runs during SSR too, so the
  // server HTML carries them). Client state — the sessionStorage snapshot and
  // the saved dataset filter (S1) — is rehydrated in onMount (`restore`),
  // never during the render pass, so server HTML and hydration agree.
  untrack(() => searchState.init(page.url, data.capabilities));

  onMount(() => {
    // Rehydrate the client state before anything may write to storage or run.
    searchState.restore(data.datasets.map((d) => d.name));
    // D3: a snapshot handoff (Data page "Open", admin review) reopens a rated
    // search with its original results page — nothing is re-run.
    const snapshot = takeSearchSnapshotHandoff();
    if (snapshot) searchState.loadSnapshot(snapshot);
  });

  const result = $derived(searchState.result);
  const modes = $derived(searchState.modes());
  const effectiveMode = $derived(searchState.effectiveMode());
  const noDatasetsSelected = $derived(searchState.noDatasetsSelected());
  const isDefaultDatasets = $derived(searchState.isDefaultDatasets());
  /** F4: the disabled Search button explains itself in visible text next to
   * itself — a dead button with no reason reads as a bug. */
  const searchDisabledReason = $derived(
    noDatasetsSelected
      ? "Select at least one dataset to search."
      : !searchState.query.trim()
        ? "Type a query to search."
        : null,
  );
  const totalPages = $derived(
    result ? Math.max(1, Math.ceil(result.total / result.page_size)) : 1,
  );

  // Run the search from a shared URL once — not again when returning to the
  // tab (the store keeps results, pagination and the `hasSearched` flag).
  // Waits for `restored` so a snapshot view (which sets `hasSearched`) is up
  // before the check — otherwise a reload of a snapshot URL would re-run it.
  $effect(() => {
    if (
      searchState.restored &&
      !searchState.hasSearched &&
      searchState.query.trim() &&
      untrack(() => params.get("q"))
    ) {
      void searchState.search(1);
    }
  });

  // Persist the dataset filter (localStorage, S1) and the inputs (sessionStorage).
  // Both wait for `restored`: before rehydration the state is still the
  // URL-seeded default, and writing it would clobber the saved snapshot.
  $effect(() => {
    if (!searchState.restored) return;
    searchState.persistDatasets();
  });
  $effect(() => {
    if (!searchState.restored) return;
    searchState.snapshot();
  });

  // D3: the "viewing snapshot" banner dies as soon as an input deviates.
  $effect(() => {
    if (!searchState.restored) return;
    searchState.syncSnapshotView();
  });

  function onKeydown(event: KeyboardEvent) {
    if (
      event.key === "Enter" &&
      (event.ctrlKey || event.metaKey || searchState.queryType === "text") &&
      !event.shiftKey
    ) {
      event.preventDefault();
      void searchState.search(1);
    }
  }
</script>

<svelte:head><title>Search · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <!-- Toolbar -->
    <!-- F7: the band's inner wrapper shares the console container's
         max-width and gutter, so the title sits exactly on the console's
         left edge at every width — the console is centred *with* its
         title, not the title orphaned at the page gutter. -->
    <div class="flex border-b lg:min-h-12">
      <div
        class="mx-auto flex w-full max-w-5xl items-center gap-2 px-3 py-2 md:px-6 lg:py-0"
      >
        <h1 class="text-base font-semibold">Search</h1>
        <div class="ml-auto flex items-center gap-2">
          <!-- F6: below sm there is no hover, so the icon-only toggle carries
               its label and a 44px target instead of relying on the title. -->
          <Button
            variant={searchState.panelOpen ? "secondary" : "ghost"}
            class="sm:size-8 max-sm:h-11 max-sm:gap-1.5 max-sm:px-3"
            aria-label="Toggle configuration panel"
            aria-pressed={searchState.panelOpen}
            onclick={() => (searchState.panelOpen = !searchState.panelOpen)}
          >
            <SlidersIcon class="size-4" />
            <span class="hidden max-sm:inline">Search settings</span>
          </Button>
        </div>
      </div>
    </div>

    <!-- D3: snapshot view — the page shows a rated search as it was seen.
         The banner dies on any input deviation or a new search (see the store). -->
    {#if searchState.snapshotView}
      <div class="border-b bg-muted/40">
        <div
          class="mx-auto flex w-full max-w-5xl items-center gap-2 px-3 py-1.5 text-xs md:px-6"
          data-testid="snapshot-banner"
        >
          <span class="min-w-0 truncate"
            >Viewing snapshot: {searchState.snapshotView.label}</span
          >
          <Button
            size="sm"
            variant="ghost"
            class="ml-auto h-6 px-2 text-xs"
            onclick={() => searchState.exitSnapshot()}
          >
            Exit
          </Button>
        </div>
      </div>
    {/if}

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
          void searchState.search(1);
        }}
      >
        <div class="flex flex-wrap items-end gap-x-6 gap-y-3">
          <div class="grid gap-1.5">
            <span class="text-xs font-medium text-muted-foreground">Find</span>
            <ToggleGroup.Root
              type="single"
              variant="outline"
              size="sm"
              value={searchState.target}
              onValueChange={(v) =>
                v && (searchState.target = v as SearchTarget)}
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
              value={searchState.queryType}
              onValueChange={(v) =>
                v && (searchState.queryType = v as QueryType)}
              aria-label="Query type"
            >
              <ToggleGroup.Item value="text">Text</ToggleGroup.Item>
              <ToggleGroup.Item value="diagram">Diagram</ToggleGroup.Item>
            </ToggleGroup.Root>
          </div>
          {#if modes.length > 0}
            <div class="grid gap-1.5">
              <Label for="search-mode" class="text-xs text-muted-foreground"
                >Mode</Label
              >
              <Select.Root
                type="single"
                value={effectiveMode ?? ""}
                onValueChange={(v) => (searchState.mode = v as SearchMode)}
              >
                <!-- A single-method combination still shows the mode, disabled
                     rather than hidden: the user can see which method will run
                     even though there is nothing to choose. -->
                <Select.Trigger
                  id="search-mode"
                  size="sm"
                  class="w-32"
                  disabled={modes.length <= 1}
                  >{effectiveMode ?? "–"}</Select.Trigger
                >
                <!-- C10 pins the list to the trigger width; the shared popover's
                     `min-w-36` floor would otherwise make it wider than the
                     w-32 trigger, leaving a bare strip beside the items. Drop the
                     floor here so the list (and the green selected bar) fill the
                     popover exactly. -->
                <Select.Content class="min-w-0">
                  {#each modes as m (m)}
                    <Select.Item value={m} label={m}>{m}</Select.Item>
                  {/each}
                </Select.Content>
              </Select.Root>
            </div>
          {/if}
          <!-- The submit action rides on the same row as the filters, right
               aligned, sized to match the sm controls so the row shares one
               height and baseline. -->
          <Button
            type="submit"
            size="sm"
            class="ml-auto gap-1.5 max-sm:h-11"
            disabled={!searchState.query.trim() ||
              searchState.loading ||
              noDatasetsSelected}
          >
            <SearchIcon class="size-4" /> Search
          </Button>
          {#if modes.length === 1}
            <p class="w-full text-xs text-muted-foreground">
              Only one search method is available for this selection — searches
              will use {effectiveMode}.
            </p>
          {/if}
        </div>
        <div class="flex flex-col gap-2 sm:flex-row sm:items-start">
          <Textarea
            bind:value={searchState.query}
            onkeydown={onKeydown}
            rows={searchState.queryType === "diagram" ? 6 : 2}
            aria-label="Query"
            placeholder={searchState.queryType === "text"
              ? searchState.target === "specifications"
                ? "e.g. online shop with recommendations and payment"
                : "Describe the architecture you are looking for"
              : "@startuml\n[Web Client] --( Order_I\n[Order Manager] -- Order_I\n@enduml"}
            class="min-h-10 flex-1 resize-y {searchState.queryType === 'diagram'
              ? 'font-mono text-xs'
              : 'text-sm'}"
          />
        </div>
        <!-- F4: the disabled Search button states its reason in visible text
             instead of leaving a dead button unexplained. -->
        {#if searchDisabledReason}
          <p class="text-xs text-muted-foreground">{searchDisabledReason}</p>
        {/if}
      </form>

      {#if searchState.error}
        <Alert.Root variant="destructive">
          <Alert.Title>Search failed</Alert.Title>
          <Alert.Description>{searchState.error}</Alert.Description>
        </Alert.Root>
      {/if}

      {#if searchState.loading}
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
              <!-- F5: the row is a container, not one click target: the open
                   action (button) and the rating rail are siblings, so a rating
                   can never open the hit — no stopPropagation wrapper, no
                   pr-28 reserve, and the score leaves the click zone. -->
              <li
                class="flex items-stretch overflow-hidden rounded-lg border transition-colors hover:bg-muted/60"
              >
                <button
                  type="button"
                  class="grid min-w-0 flex-1 cursor-pointer gap-1 p-3 text-left focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring focus-visible:outline-none"
                  onclick={() => searchState.openHit(hit)}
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
                    <!-- F5: a visible open affordance at the row end — the row
                         used to give no signal that it opens. -->
                    <ChevronRightIcon
                      class="mt-0.5 size-4 shrink-0 text-muted-foreground"
                      aria-hidden="true"
                    />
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
                <!-- F5: the right rail carries score and rating, separated from
                     the open action by a hairline; the labels say what each is. -->
                <div
                  class="flex w-32 shrink-0 flex-col items-center gap-1.5 border-l px-2 py-2"
                >
                  <span class="text-xs text-muted-foreground">Score</span>
                  <span
                    class="font-mono text-sm text-foreground tabular-nums"
                    title="Higher is closer to the query."
                    >{hit.score.toFixed(3)}</span
                  >
                  <span class="h-px w-full bg-border" aria-hidden="true"></span>
                  <span class="text-xs text-muted-foreground">Rate</span>
                  {#key searchState.searchContext?.id}
                    <FeedbackButton
                      compact
                      session={data.session}
                      targetType="search"
                      targetId={searchState.hitFeedbackId(hit)}
                      snapshot={searchState.hitSnapshot(hit, i)}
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
                onclick={() => searchState.search(result!.page - 1)}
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
                onclick={() => searchState.search(result!.page + 1)}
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

  <ConfigPanel bind:open={searchState.panelOpen} title="Search settings">
    <SearchConfigForm
      datasets={data.datasets}
      bind:selection={searchState.datasets}
    />
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultDatasets}
        onclick={() => searchState.restoreDefaults()}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>

<ItemViewerDialog
  bind:open={searchState.viewerOpen}
  bind:selected={searchState.viewerSelected}
  title={searchState.viewerItem?.title ?? "Loading…"}
  subtitle={searchState.viewerItem
    ? `${searchState.viewerItem.item_id} · ${datasetTitle(searchState.viewerItem.dataset)}`
    : undefined}
  specification={searchState.viewerItem?.specification ?? ""}
  diagrams={(searchState.viewerItem?.diagrams ?? []).map((d) => ({
    id: d.diagram_id,
    label: d.diagram_id,
    content: d.content,
  }))}
  loading={searchState.viewerLoading}
  error={searchState.viewerError}
>
  {#snippet actions()}
    <Button
      size="sm"
      variant="outline"
      class="gap-1.5"
      onclick={() => searchState.evaluateItem()}
    >
      <ScaleIcon class="size-4" /> Open in Evaluate
    </Button>
  {/snippet}
</ItemViewerDialog>
