/**
 * AgenticOutputView (G19): thinking cards auto-open while the run streams so the
 * reasoning stays visible as it arrives (G5); when the run ends the auto-opened
 * cards collapse again — a long agentic run used to leave every thinking card
 * expanded over the final diagram. Cards the user opened themselves survive the
 * collapse, and the collapsed thinking trigger never leaks the thought: only the
 * output step keeps a title-row preview.
 */
import { describe, expect, it } from "vitest";
import { render, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import type { TraceStep } from "$lib/api/schema";

import AgenticOutputView from "./AgenticOutputView.svelte";

const thinking = (content: string): TraceStep => ({
  type: "thinking",
  content,
});
const toolCall = (name: string): TraceStep => ({
  type: "tool_call",
  id: `call-${name}`,
  name,
});
const output = (content: string): TraceStep => ({ type: "output", content });

const triggers = (container: HTMLElement) => [
  ...container.querySelectorAll<HTMLElement>('[data-slot="accordion-trigger"]'),
];
const isOpen = (container: HTMLElement, index: number) =>
  triggers(container)[index]?.getAttribute("aria-expanded") === "true";

describe("AgenticOutputView (G19)", () => {
  it("auto-opens a thinking card while the run streams", async () => {
    const { container } = render(AgenticOutputView, {
      props: {
        steps: [thinking("Weighing the interface names…")],
        isGenerating: true,
      },
    });
    await waitFor(() => expect(isOpen(container, 0)).toBe(true));
  });

  it("collapses the auto-opened card when the run ends", async () => {
    const steps = [thinking("Weighing the interface names…")];
    const { container, rerender } = render(AgenticOutputView, {
      props: { steps, isGenerating: true },
    });
    await waitFor(() => expect(isOpen(container, 0)).toBe(true));
    await rerender({ steps, isGenerating: false });
    await waitFor(() => expect(isOpen(container, 0)).toBe(false));
  });

  it("collapses every streamed thinking card, not just the last one", async () => {
    const { container, rerender } = render(AgenticOutputView, {
      props: { steps: [] as TraceStep[], isGenerating: true },
    });
    // Steps arrive one at a time while the run streams; each new thinking step
    // auto-opens and the earlier ones stay open (G5) — that is exactly the
    // pile-up G19 removes when the run ends.
    await rerender({ steps: [thinking("first thought")], isGenerating: true });
    await waitFor(() => expect(isOpen(container, 0)).toBe(true));
    await rerender({
      steps: [thinking("first thought"), toolCall("search")],
      isGenerating: true,
    });
    const steps = [
      thinking("first thought"),
      toolCall("search"),
      thinking("second thought"),
    ];
    await rerender({ steps, isGenerating: true });
    await waitFor(() => expect(isOpen(container, 2)).toBe(true));
    expect(isOpen(container, 0)).toBe(true);
    await rerender({ steps, isGenerating: false });
    await waitFor(() => {
      expect(isOpen(container, 0)).toBe(false);
      expect(isOpen(container, 2)).toBe(false);
    });
    // The tool card was never auto-opened and stays closed.
    expect(isOpen(container, 1)).toBe(false);
  });

  it("leaves a card the user opened manually open when the run ends", async () => {
    const user = userEvent.setup();
    const steps = [toolCall("search"), thinking("pondering the result…")];
    const { container, rerender } = render(AgenticOutputView, {
      props: { steps, isGenerating: true },
    });
    await waitFor(() => expect(isOpen(container, 1)).toBe(true));
    await user.click(triggers(container)[0]!);
    await waitFor(() => expect(isOpen(container, 0)).toBe(true));
    await rerender({ steps, isGenerating: false });
    await waitFor(() => expect(isOpen(container, 1)).toBe(false));
    // Manual intent survives: only the auto-opened card collapses.
    expect(isOpen(container, 0)).toBe(true);
  });

  it("shows no thought in a collapsed thinking trigger", async () => {
    const thought = "The component diagram needs a provided interface here…";
    const { container, rerender } = render(AgenticOutputView, {
      props: { steps: [thinking(thought)], isGenerating: true },
    });
    await waitFor(() => expect(isOpen(container, 0)).toBe(true));
    await rerender({ steps: [thinking(thought)], isGenerating: false });
    await waitFor(() => expect(isOpen(container, 0)).toBe(false));
    const triggerText = triggers(container)[0]?.textContent ?? "";
    expect(triggerText).not.toContain("provided interface");
    expect(triggerText.toLowerCase()).toContain("thinking");
  });

  it("keeps the output step's title-row preview", async () => {
    const { container } = render(AgenticOutputView, {
      props: { steps: [output("@startuml final answer")], isGenerating: false },
    });
    const triggerText = triggers(container)[0]?.textContent ?? "";
    expect(triggerText).toContain("@startuml final answer");
  });
});
