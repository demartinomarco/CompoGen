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
    // A selection exists, so no warning shows.
    expect(
      screen.queryByText("At least one dataset must stay selected."),
    ).toBeNull();
  });

  it("Select all sends null", async () => {
    const { onchange, user } = setup(["lissa"]);
    await user.click(screen.getByRole("button", { name: "Select all" }));
    expect(onchange).toHaveBeenLastCalledWith(null);
  });

  it("unchecking the last dataset empties the selection", async () => {
    const { onchange, user } = setup(["lissa"]);
    await user.click(checkbox("lissa"));
    expect(onchange).toHaveBeenLastCalledWith([]);
    expect(checkbox("lissa").getAttribute("aria-checked")).toBe("false");
  });

  it("reselecting from an empty selection makes it explicit", async () => {
    const { onchange, user } = setup([]);
    await user.click(checkbox("SE"));
    expect(onchange).toHaveBeenLastCalledWith(["se2_exams"]);
  });

  it("warns about an empty selection and offers Select all", () => {
    setup([]);
    expect(checkbox("lissa").getAttribute("aria-checked")).toBe("false");
    expect(
      screen.getByText("At least one dataset must stay selected."),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Select all" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("unchecking one dataset of 'all' selects the others explicitly", async () => {
    const { onchange, user } = setup(null);
    await user.click(checkbox("lissa"));
    expect(onchange).toHaveBeenLastCalledWith(["se2_exams"]);
  });

  it("disabled turns off the boxes and the button", () => {
    setup(["lissa"], true);
    expect(checkbox("lissa")).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Select all" })).toHaveProperty(
      "disabled",
      true,
    );
  });
});
