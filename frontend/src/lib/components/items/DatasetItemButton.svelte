<script lang="ts">
  import { itemViewer } from "$lib/stores/item-viewer.svelte";

  /**
   * Renders a dataset item reference (id or custom label) as a link-like button that opens the
   * canonical item window (`ItemViewerDialog`, hosted per page and bound to `itemViewer`).
   * `diagramId` preselects the matched diagram when the item has it (G11).
   */
  let {
    itemId,
    diagramId = null,
    label,
  }: {
    itemId: string;
    diagramId?: string | null;
    label?: string;
  } = $props();
</script>

<button
  type="button"
  class="text-xs text-primary underline-offset-2 hover:underline"
  title={itemId}
  onclick={() => itemViewer.show(itemId, diagramId)}
>
  {label ?? itemId}
</button>
