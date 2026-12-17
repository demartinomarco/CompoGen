<script lang="ts">
  import { Combobox } from "bits-ui";
  import ItemViewerDialog from "./ItemViewerDialog.svelte";
  import { getItem } from "$lib/api/client";
  import type { DatasetInfo, ItemDetail } from "$lib/api/schema";
  import { datasetTitle } from "$lib/datasets";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import EyeIcon from "@lucide/svelte/icons/eye";
  import CheckIcon from "@lucide/svelte/icons/check";

  type ItemRow = { id: string; name: string };
  type DatasetGroup = { name: string; items: ItemRow[] };

  /**
   * Manual companion of the random DemoPicker: pick any dataset item by
   * name. Both drive the same specification/source-item state; when the spec
   * diverges from the selected item (`custom`) the field shows "Custom" —
   * the item itself stays the leak-prevention source. Every item can be
   * previewed in the ItemViewerDialog.
   */
  let {
    datasets,
    selectedId = null,
    custom = false,
    onselect,
  }: {
    datasets: DatasetInfo[];
    selectedId?: string | null;
    custom?: boolean;
    onselect: (itemId: string) => void;
  } = $props();

  let open = $state(false);
  let query = $state("");
  let inputRef = $state<HTMLInputElement | null>(null);
  /** True while the field shows the untouched selection label (see effect). */
  let untouched = $state(true);

  /** All dataset items (typeahead + title lookup). */
  const allItems = $derived<ItemRow[]>(
    datasets.flatMap((d) => d.items.map((i) => ({ id: i.id, name: i.name }))),
  );

  /** Items grouped by dataset, filtered by the query (item or dataset name). */
  const groups = $derived.by(() => {
    const q = query.trim().toLowerCase();
    if (!q)
      return datasets.map((d) => ({
        name: d.name,
        items: d.items.map((i) => ({ id: i.id, name: i.name })),
      }));
    const result: DatasetGroup[] = [];
    for (const d of datasets) {
      const titleHit = datasetTitle(d.name).toLowerCase().includes(q);
      const items = d.items
        .filter((i) => titleHit || i.name.toLowerCase().includes(q))
        .map((i) => ({ id: i.id, name: i.name }));
      if (items.length) result.push({ name: d.name, items });
    }
    return result;
  });

  /** Flat list for the combobox typeahead (Root `items`). */
  const items = $derived(allItems.map((i) => ({ value: i.id, label: i.name })));

  const selectedTitle = $derived(
    selectedId
      ? (allItems.find((i) => i.id === selectedId)?.name ?? selectedId)
      : "",
  );

  // The field shows the current selection ("Custom" when the spec diverged
  // from the item) — also while the list is open; typing replaces it.
  const fieldValue = $derived(custom ? "Custom" : selectedTitle);
  const rootValue = $derived(selectedId && !custom ? selectedId : "");

  function handleValueChange(value: string) {
    // Deselection is ignored: the selection lives in the page state.
    if (!value) return;
    onselect(value);
  }

  function handleOpenChangeComplete(isOpen: boolean) {
    if (!isOpen) query = "";
  }

  // bits-ui keeps whatever was typed in the input across open/close cycles,
  // so the field is synced explicitly on transitions: opening shows the
  // selection label selected (typing starts a fresh search), closing restores
  // it. The effect deliberately does not read `query`, so typing is untouched.
  $effect(() => {
    if (!inputRef) return;
    inputRef.value = fieldValue;
    if (!open) return;
    untouched = true;
    inputRef.select();
    // A list closed moments ago may still be finishing its exit transition;
    // its cleanup can collapse the selection right after we set it. Re-apply
    // once settled — but only while the user has not started typing.
    const timer = setTimeout(() => {
      if (untouched) inputRef?.select();
    }, 500);
    return () => clearTimeout(timer);
  });

  // -- Item viewer (per row and for the current selection) --

  let viewOpen = $state(false);
  let viewItem = $state<ItemDetail | null>(null);
  let viewSelected = $state<string | undefined>(undefined);
  let viewLoading = $state(false);
  let viewError = $state("");
  /** Guards against out-of-order responses when items are previewed quickly. */
  let viewRequest = 0;

  async function view(itemId: string) {
    const request = ++viewRequest;
    viewOpen = true;
    viewLoading = true;
    viewError = "";
    viewItem = null;
    viewSelected = undefined;
    try {
      const item = await getItem(itemId);
      if (request !== viewRequest) return;
      viewItem = item;
    } catch (e) {
      if (request === viewRequest) viewError = (e as Error).message;
    } finally {
      if (request === viewRequest) viewLoading = false;
    }
  }
</script>

<Combobox.Root
  type="single"
  {items}
  value={rootValue}
  bind:open
  inputValue={fieldValue}
  onValueChange={handleValueChange}
  onOpenChangeComplete={handleOpenChangeComplete}
>
  <div class="flex min-w-0 flex-1 items-center gap-1">
    <!-- R2-b: shrinks with the toolbar instead of keeping a fixed width, so it
         never runs under the run actions when the settings panel narrows the
         column. Floor is 5rem below sm (the 280px Fold-cover row only has
         ~256px for select + separator + button + this field) and 6rem from sm
         up, where the toolbar has room again. -->
    <div class="relative min-w-20 flex-1 sm:min-w-24 sm:max-w-52">
      <Combobox.Input
        bind:ref={inputRef}
        class="border-input placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 dark:bg-input/30 h-8 w-full rounded-lg border bg-transparent pr-7 pl-2.5 text-sm outline-none transition-colors focus-visible:ring-3 max-sm:h-11"
        placeholder="Or pick an item…"
        aria-label="Search the dataset items"
        onclick={() => (open = true)}
        oninput={(e) => {
          const v = e.currentTarget.value;
          // The field may still show the untouched label when this fires (the
          // selection can be lost by a closing list's cleanup). If the label
          // survived the keystroke, the user means a fresh search: correct the
          // value BEFORE bits-ui's composed oninput runs, so its internal
          // state and the rendered field agree.
          const freshSearch =
            untouched &&
            fieldValue.length > 0 &&
            v.startsWith(fieldValue) &&
            v.length > fieldValue.length;
          untouched = false;
          if (freshSearch) {
            const typed = v.slice(fieldValue.length);
            e.currentTarget.value = typed;
            query = typed;
          } else {
            query = v;
          }
        }}
      />
      <Combobox.Trigger
        class="absolute top-1/2 right-1.5 flex size-6 -translate-y-1/2 touch-none items-center justify-center rounded-md text-muted-foreground outline-hidden max-sm:size-8"
        aria-label="Open the dataset items list"
      >
        <ChevronDownIcon class="size-4" />
      </Combobox.Trigger>
    </div>
  </div>

  <Combobox.Portal>
    <Combobox.Content
      class="bg-popover text-popover-foreground z-50 w-[var(--bits-combobox-anchor-width)] min-w-72 rounded-lg border p-1 shadow-md outline-hidden"
      sideOffset={4}
    >
      <Combobox.Viewport class="max-h-72">
        {#each groups as group (group.name)}
          <Combobox.Group>
            <Combobox.GroupHeading
              class="text-muted-foreground px-2 py-1 text-xs font-medium"
            >
              {datasetTitle(group.name)} ({group.items.length})
            </Combobox.GroupHeading>
            {#each group.items as item (item.id)}
              <Combobox.Item
                value={item.id}
                label={item.name}
                class="data-highlighted:bg-accent data-highlighted:text-accent-foreground [&_svg]:pointer-events-none flex w-full cursor-default items-center gap-1 rounded-md py-1 pr-1 pl-2 text-sm outline-hidden select-none"
              >
                {#snippet children({ selected })}
                  <span class="min-w-0 flex-1 truncate">{item.name}</span>
                  <button
                    type="button"
                    class="hover:bg-accent hover:text-foreground rounded p-1 text-muted-foreground"
                    aria-label={`View ${item.name}`}
                    onclick={(e) => {
                      e.stopPropagation();
                      view(item.id);
                    }}
                    onpointerdown={(e) => e.stopPropagation()}
                    onpointerup={(e) => e.stopPropagation()}
                    onkeydown={(e) => e.stopPropagation()}
                  >
                    <EyeIcon class="size-3.5" />
                  </button>
                  {#if selected}
                    <CheckIcon class="size-3.5 shrink-0" />
                  {/if}
                {/snippet}
              </Combobox.Item>
            {/each}
          </Combobox.Group>
        {:else}
          <p class="text-muted-foreground px-2 py-1.5 text-sm">
            {query.trim()
              ? `No items match "${query.trim()}".`
              : "No dataset items available."}
          </p>
        {/each}
      </Combobox.Viewport>
    </Combobox.Content>
  </Combobox.Portal>
</Combobox.Root>

<ItemViewerDialog
  bind:open={viewOpen}
  bind:selected={viewSelected}
  title={viewItem?.title ?? "Loading…"}
  subtitle={viewItem
    ? `${viewItem.item_id} · ${datasetTitle(viewItem.dataset)}`
    : undefined}
  specification={viewItem?.specification ?? ""}
  diagrams={(viewItem?.diagrams ?? []).map((d) => ({
    id: d.diagram_id,
    label: d.diagram_id,
    content: d.content,
  }))}
  loading={viewLoading}
  error={viewError}
/>
