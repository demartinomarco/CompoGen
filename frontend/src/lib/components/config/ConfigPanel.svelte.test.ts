import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/svelte";
import { createRawSnippet } from "svelte";
import ConfigPanel from "./ConfigPanel.svelte";

// jsdom's matchMedia is a stub that never matches; emulate the viewport the
// component should see so MediaQuery resolves to the expected branch.
function setViewport(desktop: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: vi.fn((query: string) => ({
      matches: desktop && query.includes("1024"),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

// Let onMount (which decides the branch) and the resulting flush settle.
const settle = () => new Promise((r) => setTimeout(r, 50));

function setup(props: { open?: boolean } = {}) {
  return render(ConfigPanel, {
    props: {
      title: "Generation settings",
      open: props.open ?? false,
      children: createRawSnippet(() => ({ render: () => "<div></div>" })),
    },
  });
}

describe("ConfigPanel", () => {
  beforeEach(() => {
    document.body.removeAttribute("style");
  });

  afterEach(() => {
    document.body.removeAttribute("style");
  });

  it("renders the column on large screens when open", async () => {
    setViewport(true);
    setup({ open: true });
    await settle();
    expect(
      screen.getByRole("complementary", { name: "Generation settings" }),
    ).toBeTruthy();
  });

  it("renders nothing on large screens while closed", async () => {
    setViewport(true);
    setup({ open: false });
    await settle();
    expect(document.querySelector("aside")).toBeNull();
  });

  it("renders the sheet on small screens when open", async () => {
    setViewport(false);
    setup({ open: true });
    await settle();
    expect(screen.getByText("Generation settings")).toBeTruthy();
  });

  // Regression: the panel is restored open after a client-side navigation
  // (panelOpen lives in the page store). The undecided first render used to
  // mount the sheet branch with `open` true, and the onMount branch flip tore
  // it down within the same flush — before bits-ui's deferred scroll-lock
  // cleanup ever ran. The body then kept `pointer-events: none` and the whole
  // page stopped responding to clicks until a reload.
  it("does not lock the body when mounting open on large screens", async () => {
    setViewport(true);
    const { unmount } = setup({ open: true });
    await settle();
    expect(document.body.getAttribute("style")).toBeNull();
    await unmount();
    await settle();
    expect(document.body.getAttribute("style")).toBeNull();
  });

  it("does not lock the body when mounting closed on large screens", async () => {
    setViewport(true);
    const { unmount } = setup({ open: false });
    await settle();
    expect(document.body.getAttribute("style")).toBeNull();
    await unmount();
    await settle();
    expect(document.body.getAttribute("style")).toBeNull();
  });
});
