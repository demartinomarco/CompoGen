<script lang="ts">
  import { Button } from "$lib/components/ui/button/index.js";
  import { api, unwrap } from "$lib/api/client";
  import type { FeedbackRating, SessionInfo } from "$lib/api/schema";
  import { uniqueId } from "$lib/id";
  import { feedbackState } from "$lib/stores/feedback.svelte";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import { toast } from "svelte-sonner";

  /**
   * Thumbs up / thumbs down on a generation, evaluation or search result (one hit). Only logged-in,
   * authorized users can send feedback: for everyone else the buttons stay clickable but prompt the
   * same way Save does — the login dialog for anonymous visitors, an info toast for accounts waiting
   * for authorization (C25). Saved targets are referenced by id; unsaved results (and search hits)
   * send a `snapshot`, with the record id or a client id as `target_id`.
   *
   * The pressed state comes from the shared feedback store (loaded from `GET /v1/feedback`), so a like
   * survives reloads, tab switches and — after a save — the switch from the record id to the saved id:
   * the server adopts pre-save feedback onto the saved row, and the button still resolves it through the
   * record id until the store reloads. Clicking the active thumb again withdraws the rating
   * (`DELETE /v1/feedback`): re-clicking is the undo.
   */
  let {
    session,
    targetType,
    targetId,
    snapshot = null,
    disabled = false,
    compact = false,
  }: {
    session: SessionInfo;
    targetType: "generation" | "evaluation" | "search";
    /** Id of the saved target (no snapshot sent). */
    targetId: string | null | undefined;
    /** The unsaved result (or search context), used when `targetId` is not set. */
    snapshot?: Record<string, unknown> | null;
    disabled?: boolean;
    /** Smaller buttons, for use inside list rows. The default matches the `sm` toolbar
     * buttons (h-7) they sit next to on Generate and Evaluate. F5: the compact
     * variant carries a 32px target — 24px in a row is below the touch floor. */
    compact?: boolean;
  } = $props();

  const allowed = $derived(Boolean(session.user && session.can_save));
  const tooltip = $derived(
    !session.user
      ? "Log in to give feedback"
      : !session.can_save
        ? "Your account is waiting for authorization: feedback is disabled until then"
        : "",
  );

  const effectiveId = $derived.by(() => {
    if (targetId) return targetId;
    if (!snapshot) return null;
    const id = snapshot.id;
    return typeof id === "string" && id ? id : uniqueId();
  });

  /** The unsaved record/report id inside the snapshot, if it carries one. */
  const recordId = $derived.by(() => {
    const id = snapshot?.id;
    return typeof id === "string" && id ? id : null;
  });

  let busy = $state(false);
  $effect(() => {
    void feedbackState.load(allowed ? session.user!.id : null);
  });
  const current = $derived.by(() => {
    if (!effectiveId) return null;
    const direct = feedbackState.ratingFor(effectiveId);
    if (direct) return direct;
    // Saving moves the feedback row onto the saved id (server-side); until the store reloads,
    // the record/report id still refers to the same like.
    return recordId ? feedbackState.ratingFor(recordId) : null;
  });

  /**
   * Anonymous and pending users cannot send feedback; instead of an inert disabled button
   * (C25), a click prompts login like Save does, or explains the pending state.
   */
  function promptForAccess() {
    if (!session.user) {
      authDialog.show("login", "Log in to give feedback.");
      return;
    }
    toast.info(
      "Your account is waiting for authorization by an administrator.",
    );
  }

  async function send(rating: FeedbackRating) {
    const id = effectiveId;
    if (!allowed || !id || busy) return;
    if (current === rating) {
      // Re-clicking the active thumb withdraws the rating — the undo: the
      // row is deleted server-side, not re-sent.
      busy = true;
      try {
        const result = await api.DELETE("/v1/feedback", {
          params: { query: { target_type: targetType, target_id: id } },
        });
        if (!result.response.ok) unwrap(result);
        feedbackState.forget(id);
        toast.success("Feedback removed");
      } catch (e) {
        toast.error((e as Error).message);
      } finally {
        busy = false;
      }
      return;
    }
    busy = true;
    try {
      unwrap(
        await api.POST("/v1/feedback", {
          body: {
            target_type: targetType,
            target_id: id,
            rating,
            snapshot: targetId && targetType !== "search" ? null : snapshot,
          },
        }),
      );
      feedbackState.remember(id, rating);
      toast.success("Thanks for the feedback");
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      busy = false;
    }
  }
</script>

<span
  class="inline-flex gap-1"
  role="group"
  aria-label="Feedback"
  title={tooltip || undefined}
>
  <Button
    variant={current === "up" ? "default" : "outline"}
    size="icon"
    class={compact ? "size-8" : "size-7"}
    aria-label="Thumbs up"
    aria-pressed={current === "up"}
    disabled={disabled || !effectiveId || busy}
    onclick={() => (allowed ? send("up") : promptForAccess())}
  >
    <ThumbsUpIcon class="size-4" />
  </Button>
  <Button
    variant={current === "down" ? "destructive" : "outline"}
    size="icon"
    class={compact ? "size-8" : "size-7"}
    aria-label="Thumbs down"
    aria-pressed={current === "down"}
    disabled={disabled || !effectiveId || busy}
    onclick={() => (allowed ? send("down") : promptForAccess())}
  >
    <ThumbsDownIcon class="size-4" />
  </Button>
</span>
