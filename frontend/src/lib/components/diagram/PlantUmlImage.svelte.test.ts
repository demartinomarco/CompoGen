/**
 * C19: a render failure shows the server's message as text — no error image.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/svelte";
import PlantUmlImage from "./PlantUmlImage.svelte";

const DETAIL = [
  "PlantUML version 1.2026.10 / a00edda [2026-11-11 11:25:09 UTC]",
  "[From string (line 2) ]",
  "@startuml",
  "^^^^",
  "Alice !!!",
  "Syntax Error? (Assumed diagram type: sequence)",
].join("\n");

describe("PlantUmlImage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the renderer's error message as text, not as an image", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: DETAIL }), {
          status: 422,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    render(PlantUmlImage, {
      props: { source: "@startuml\nAlice !!!\n@enduml", onUseGraph: () => {} },
    });
    // The render is debounced (300 ms), then the mocked failure lands.
    await vi.waitFor(
      () => expect(screen.getByText(/Syntax Error\?/)).toBeTruthy(),
      { timeout: 5000 },
    );
    // Message instead of picture: no <img> was created, and the graph fallback is offered.
    expect(document.querySelector("img")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Show the graph view" }),
    ).toBeTruthy();
  });
});
