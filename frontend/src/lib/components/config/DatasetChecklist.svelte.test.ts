import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import type { DatasetInfo } from "$lib/api/schema";
import DatasetChecklist from "./DatasetChecklist.svelte";

const datasets = [
  { name: "se2_exams", items: [{}, {}] },
  { name: "lissa", items: [{}] },
] as unknown as DatasetInfo[];

function setup(value: string[] | null, disabled = false) {
  const onchange = vi.fn();
  render(DatasetChecklist, {
    props: { id: "ds", datasets, value, onchange, disabled },
  });
  return { onchange, user: userEvent.setup() };
}

const checkbox = (name: string) =>
  screen.getByRole("checkbox", { name: new RegExp(name, "i") });

describe("DatasetChecklist", () => {
  it("null means all datasets: every box checked, Select all disabled", () => {
    setup(null);
    expect(checkbox("SE").getAttribute("aria-checked")).toBe("true");
    expect(checkbox("lissa").getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("button", { name: "Select all" })).toHaveProperty(
      "disabled",
      true,
    );
    expect(screen.getByRole("button", { name: "Deselect all" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("Deselect all sends [] and Select all sends null", async () => {
    const { onchange, user } = setup(null);
    await user.click(screen.getByRole("button", { name: "Deselect all" }));
    expect(onchange).toHaveBeenLastCalledWith([]);

    const second = setup(["lissa"]);
    await second.user.click(
      screen.getAllByRole("button", { name: "Select all" })[1],
    );
    expect(second.onchange).toHaveBeenLastCalledWith(null);
  });

  it("an explicit [] unchecks everything and disables Deselect all", () => {
    setup([]);
    expect(checkbox("lissa").getAttribute("aria-checked")).toBe("false");
    expect(screen.getByRole("button", { name: "Deselect all" })).toHaveProperty(
      "disabled",
      true,
    );
  });

  it("unchecking one dataset of 'all' selects the others explicitly", async () => {
    const { onchange, user } = setup(null);
    await user.click(checkbox("lissa"));
    expect(onchange).toHaveBeenLastCalledWith(["se2_exams"]);
  });

  it("disabled turns off the boxes and both buttons", () => {
    setup(["lissa"], true);
    expect(checkbox("lissa")).toHaveProperty("disabled", true);
    for (const name of ["Select all", "Deselect all"])
      expect(screen.getByRole("button", { name })).toHaveProperty(
        "disabled",
        true,
      );
  });
});
