<script lang="ts">
  import { itemViewer } from "$lib/stores/item-viewer.svelte";

  /**
   * Renders a dataset item reference (id or custom label) as a link-like button that opens the
   * canonical item window (`ItemViewerDialog`, hosted per page and bound to `itemViewer`).
   * `diagramId` preselects the matched diagram when the item has it (G11).
   * `disabled` renders it inert and muted — used where a section is suspended
   * (agentic mode), so the reference stays readable but cannot be opened.
   */
  let {
    itemId,
    diagramId = null,
    label,
    disabled = false,
  }: {
    itemId: string;
    diagramId?: string | null;
    label?: string;
    disabled?: boolean;
  } = $props();
</script>

<button
  type="button"
  class={disabled
    ? "text-xs text-muted-foreground"
    : "text-xs text-primary underline-offset-2 hover:underline"}
  {disabled}
  title={itemId}
  onclick={() => itemViewer.show(itemId, diagramId)}
>
  {label ?? itemId}
</button>
