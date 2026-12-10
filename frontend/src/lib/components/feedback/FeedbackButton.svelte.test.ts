/**
 * Feedback buttons: send thumbs up/down, keep the like when the target switches from the
 * unsaved record id to the saved id (the save flow used to drop it), restore a rating from
 * GET /v1/feedback, and prompt login (C25) for anonymous/pending sessions instead of
 * sitting inert.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import type { SessionInfo } from "$lib/api/schema";

const mocks = vi.hoisted(() => ({
  post: vi.fn(),
  get: vi.fn(),
  toast: { info: vi.fn(), success: vi.fn(), error: vi.fn() },
}));

vi.mock("$lib/api/client", () => ({
  api: { POST: mocks.post, GET: mocks.get },
  unwrap: (result: { data?: unknown; error?: unknown }) => {
    if (result?.error !== undefined) throw new Error("request failed");
    return result?.data;
  },
}));
vi.mock("svelte-sonner", () => ({ toast: mocks.toast }));

import FeedbackButton from "./FeedbackButton.svelte";
import { feedbackState } from "$lib/stores/feedback.svelte";
import { authDialog } from "$lib/stores/auth-dialog.svelte";

function session(over: Partial<SessionInfo> = {}): SessionInfo {
  return {
    user: {
      id: "u-1",
      username: "alice",
      is_admin: false,
      is_authorized: true,
      created_at: "2026-01-01T00:00:00Z",
    },
    can_save: true,
    ...over,
  };
}

const record = (id: string) => ({
  id,
  config: {},
  diagram: "@startuml\n[A]\n@enduml",
});

function ok(data: unknown) {
  return Promise.resolve({
    data,
    error: undefined,
    response: { ok: true, status: 200 },
  });
}

const up = () => screen.getByRole("button", { name: "Thumbs up" });
const down = () => screen.getByRole("button", { name: "Thumbs down" });

beforeEach(() => {
  vi.clearAllMocks();
  mocks.get.mockReturnValue(ok([]));
  mocks.post.mockReturnValue(ok({ id: "f-1" }));
  // Reset the module-scoped store (clears the ratings map and the loaded marker).
  void feedbackState.load(null);
  authDialog.open = false;
  authDialog.reason = null;
});

describe("FeedbackButton", () => {
  it("sends the snapshot for an unsaved target and presses the button", async () => {
    const user = userEvent.setup();
    render(FeedbackButton, {
      props: {
        session: session(),
        targetType: "generation",
        targetId: null,
        snapshot: record("rec-1"),
      },
    });
    await user.click(up());
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
    expect(mocks.post.mock.calls[0][1].body).toMatchObject({
      target_type: "generation",
      target_id: "rec-1",
      rating: "up",
      snapshot: { id: "rec-1" },
    });
    expect(up().getAttribute("aria-pressed")).toBe("true");
  });

  it("sends no snapshot for a saved target", async () => {
    const user = userEvent.setup();
    render(FeedbackButton, {
      props: {
        session: session(),
        targetType: "generation",
        targetId: "saved-1",
        snapshot: null,
      },
    });
    await user.click(up());
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
    expect(mocks.post.mock.calls[0][1].body).toMatchObject({
      target_id: "saved-1",
      rating: "up",
      snapshot: null,
    });
  });

  it("keeps the like when the target switches to the saved id (the save flow)", async () => {
    const user = userEvent.setup();
    const props = {
      session: session(),
      targetType: "generation" as const,
      snapshot: record("rec-1"),
    };
    const { rerender } = render(FeedbackButton, {
      props: { ...props, targetId: null },
    });
    await user.click(up());
    await waitFor(() => expect(up().getAttribute("aria-pressed")).toBe("true"));
    // Saving stores the record under a fresh row id; the server adopts the feedback onto
    // it, so the button must stay pressed through the id switch.
    await rerender({ ...props, targetId: "saved-9" });
    expect(up().getAttribute("aria-pressed")).toBe("true");
  });

  it("restores a rating from GET /v1/feedback on mount", async () => {
    mocks.get.mockReturnValue(
      ok([{ target_id: "rec-2", rating: "down", linked: false }]),
    );
    render(FeedbackButton, {
      props: {
        session: session(),
        targetType: "generation",
        targetId: null,
        snapshot: record("rec-2"),
      },
    });
    await waitFor(() =>
      expect(down().getAttribute("aria-pressed")).toBe("true"),
    );
  });

  it("prompts login for anonymous users instead of sitting inert (C25)", async () => {
    const user = userEvent.setup();
    render(FeedbackButton, {
      props: {
        session: session({ user: null, can_save: false }),
        targetType: "generation",
        targetId: null,
        snapshot: record("rec-1"),
      },
    });
    expect(up()).not.toHaveProperty("disabled", true);
    await user.click(up());
    expect(authDialog.open).toBe(true);
    expect(authDialog.mode).toBe("login");
    expect(authDialog.reason).toBe("Log in to give feedback.");
    expect(down()).not.toHaveProperty("disabled", true);
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("toasts for logged-in users waiting for authorization (C25)", async () => {
    const user = userEvent.setup();
    render(FeedbackButton, {
      props: {
        session: session({ can_save: false }),
        targetType: "generation",
        targetId: null,
        snapshot: record("rec-1"),
      },
    });
    expect(up()).not.toHaveProperty("disabled", true);
    await user.click(down());
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "Your account is waiting for authorization by an administrator.",
    );
    expect(authDialog.open).toBe(false);
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("still honors the disabled prop passed by callers", async () => {
    render(FeedbackButton, {
      props: {
        session: session(),
        targetType: "generation",
        targetId: null,
        snapshot: record("rec-1"),
        disabled: true,
      },
    });
    expect(up()).toHaveProperty("disabled", true);
    expect(down()).toHaveProperty("disabled", true);
  });
});
