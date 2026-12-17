import { beforeAll, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import type { DatasetInfo } from "$lib/api/schema";
import ItemCombobox from "./ItemCombobox.svelte";

vi.mock("$lib/api/client", () => ({ getItem: vi.fn() }));

const datasets = [
  {
    name: "se2_exams",
    items: [
      { id: "se2_exams_1", name: "Library System" },
      { id: "se2_exams_2", name: "Parking Garage" },
    ],
  },
  { name: "lissa", items: [{ id: "lissa_1", name: "Teammates" }] },
] as unknown as DatasetInfo[];

beforeAll(() => {
  // jsdom lacks what the bits-ui floating list uses. Without layout the list is never positioned,
  // so Testing Library counts it as hidden: the option queries pass `hidden: true`.
  Element.prototype.scrollIntoView ??= () => {};
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

function setup(props: { selectedId?: string | null; custom?: boolean } = {}) {
  const onselect = vi.fn();
  render(ItemCombobox, { props: { datasets, onselect, ...props } });
  return {
    onselect,
    user: userEvent.setup(),
    input: screen.getByRole("combobox") as HTMLInputElement,
  };
}

describe("ItemCombobox", () => {
  it("shows the selected item's name, or Custom when the spec diverged", () => {
    expect(setup({ selectedId: "se2_exams_2" }).input.value).toBe(
      "Parking Garage",
    );
  });

  it("shows Custom when the specification no longer matches the item", () => {
    expect(setup({ selectedId: "se2_exams_2", custom: true }).input.value).toBe(
      "Custom",
    );
  });

  it("filters by item name and selects the clicked item", async () => {
    const { user, input, onselect } = setup();
    await user.click(input);
    await user.type(input, "park");
    const options = await screen.findAllByRole("option", { hidden: true });
    expect(options.map((o) => o.textContent?.trim())).toEqual([
      "Parking Garage",
    ]);
    await user.click(options[0]);
    expect(onselect).toHaveBeenCalledWith("se2_exams_2");
  });

  it("matches a dataset title too (all its items)", async () => {
    const { user, input } = setup();
    await user.click(input);
    await user.type(input, "lissa");
    const options = await screen.findAllByRole("option", { hidden: true });
    expect(options.map((o) => o.textContent?.trim())).toEqual(["Teammates"]);
  });
});
