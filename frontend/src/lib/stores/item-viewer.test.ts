/** Shared item viewer behind the clickable dataset references (G11). */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ItemDetail } from "$lib/api/schema";

const getItem = vi.hoisted(() => vi.fn());
vi.mock("$lib/api/client", () => ({ getItem }));

const { itemViewer } = await import("./item-viewer.svelte");

const item = {
  item_id: "x",
  title: "X",
  diagrams: [{ diagram_id: "v0_base" }, { diagram_id: "v1_base" }],
} as unknown as ItemDetail;

beforeEach(() => {
  getItem.mockReset();
  itemViewer.open = false;
  itemViewer.item = null;
  itemViewer.error = "";
});

describe("itemViewer.show", () => {
  it("opens the item and preselects the referenced diagram", async () => {
    getItem.mockResolvedValue(item);
    const pending = itemViewer.show("x", "v1_base");
    expect(itemViewer.open).toBe(true);
    expect(itemViewer.loading).toBe(true);
    await pending;
    expect(getItem).toHaveBeenCalledWith("x");
    expect(itemViewer.item).toBe(item);
    expect(itemViewer.selected).toBe("v1_base");
    expect(itemViewer.loading).toBe(false);
  });

  it("drops a diagram id the item does not have", async () => {
    getItem.mockResolvedValue(item);
    await itemViewer.show("x", "v9_base");
    expect(itemViewer.selected).toBeUndefined();
  });

  it("no diagram id: nothing preselected", async () => {
    getItem.mockResolvedValue(item);
    await itemViewer.show("x", "v0_base");
    await itemViewer.show("x");
    expect(itemViewer.selected).toBeUndefined();
  });

  it("reports a failed lookup and clears the previous item", async () => {
    getItem.mockResolvedValueOnce(item);
    await itemViewer.show("x");
    getItem.mockRejectedValueOnce(new Error("Not Found"));
    await itemViewer.show("y");
    expect(itemViewer.item).toBeNull();
    expect(itemViewer.error).toBe("Not Found");
    expect(itemViewer.loading).toBe(false);
    expect(itemViewer.open).toBe(true);
  });
});
