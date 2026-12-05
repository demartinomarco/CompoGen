/**
 * One shared `ItemViewerDialog` instance (G11): dataset references — few-shot/RAG examples, agent
 * search hits, the source-item badge — open the canonical item window through this store instead
 * of duplicating a dialog per reference. Each page hosts a single `<ItemViewerDialog>` bound to it.
 */
import { getItem } from "$lib/api/client";
import type { ItemDetail } from "$lib/api/schema";

class ItemViewerState {
  open = $state(false);
  item = $state<ItemDetail | null>(null);
  selected = $state<string | undefined>(undefined);
  loading = $state(false);
  error = $state("");

  /** Opens the viewer for `itemId`, preselecting `diagramId` when the item actually has it. */
  async show(itemId: string, diagramId?: string | null) {
    this.open = true;
    this.loading = true;
    this.error = "";
    this.item = null;
    this.selected = diagramId ?? undefined;
    try {
      this.item = await getItem(itemId);
      if (
        this.selected &&
        !this.item.diagrams.some((d) => d.diagram_id === this.selected)
      ) {
        this.selected = undefined;
      }
    } catch (e) {
      this.error = (e as Error).message;
    } finally {
      this.loading = false;
    }
  }
}

export const itemViewer = new ItemViewerState();
