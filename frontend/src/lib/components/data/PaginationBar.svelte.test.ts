/**
 * Pagination bar (D6): page position, boundary buttons (links vs disabled),
 * hrefs built through the page's link helper, and the page-size select jumping
 * back to page 1.
 */
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";

const mocks = vi.hoisted(() => ({ goto: vi.fn() }));
vi.mock("$app/navigation", () => ({ goto: mocks.goto }));

import PaginationBar from "./PaginationBar.svelte";

// jsdom lacks pointer capture, which bits-ui's Select grabs on open.
beforeAll(() => {
  for (const name of ["setPointerCapture", "releasePointerCapture"] as const) {
    if (!(name in Element.prototype))
      (Element.prototype as unknown as Record<string, unknown>)[name] =
        () => {};
  }
  if (!("hasPointerCapture" in Element.prototype))
    (
      Element.prototype as unknown as Record<string, unknown>
    ).hasPointerCapture = () => false;
});

function link(params: Record<string, string | number>) {
  const url = new URL("http://localhost/data");
  for (const [k, v] of Object.entries(params))
    url.searchParams.set(k, String(v));
  return url.pathname + url.search;
}

function renderBar(over: Record<string, unknown> = {}) {
  render(PaginationBar, {
    props: {
      page: 1,
      size: 20,
      total: 45,
      pageParam: "page",
      link,
      label: "Test pagination",
      ...over,
    },
  });
}

const nav = () => screen.getByRole("navigation", { name: "Test pagination" });

describe("PaginationBar", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the page position within the total pages", () => {
    renderBar({ page: 2 });
    expect(nav().textContent).toContain("Page 2 of 3");
  });

  it("disables first/prev on page 1 and links the rest", () => {
    renderBar();
    expect(screen.getByRole("button", { name: "First page" })).toHaveProperty(
      "disabled",
      true,
    );
    expect(
      screen.getByRole("button", { name: "Previous page" }),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByRole("link", { name: "Next page" }).getAttribute("href"),
    ).toBe("/data?page=2");
    expect(
      screen.getByRole("link", { name: "Last page" }).getAttribute("href"),
    ).toBe("/data?page=3");
  });

  it("links first/prev mid-pages and disables next/last on the last page", () => {
    renderBar({ page: 3 });
    expect(
      screen.getByRole("link", { name: "First page" }).getAttribute("href"),
    ).toBe("/data?page=1");
    expect(
      screen.getByRole("link", { name: "Previous page" }).getAttribute("href"),
    ).toBe("/data?page=2");
    expect(screen.getByRole("button", { name: "Next page" })).toHaveProperty(
      "disabled",
      true,
    );
    expect(screen.getByRole("button", { name: "Last page" })).toHaveProperty(
      "disabled",
      true,
    );
  });

  it("uses the table's own page param", () => {
    renderBar({ pageParam: "evPage", page: 2 });
    expect(
      screen.getByRole("link", { name: "Previous page" }).getAttribute("href"),
    ).toBe("/data?evPage=1");
  });

  it("changing the page size jumps back to page 1", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    renderBar({ page: 2, size: 20 });
    await user.click(screen.getByRole("combobox", { name: "Rows per page" }));
    // floating-ui keeps the popup visibility:hidden in jsdom (no layout), so
    // role queries skip it — find the option by its text and click through.
    const option = await screen.findByText("50 / page");
    await user.click(option);
    expect(mocks.goto).toHaveBeenCalledWith("/data?page=1&size=50", {
      replaceState: true,
      keepFocus: true,
      noScroll: true,
    });
  });
});
