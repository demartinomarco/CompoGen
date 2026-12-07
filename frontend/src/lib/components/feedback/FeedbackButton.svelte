<script lang="ts">
  import { Button } from "$lib/components/ui/button/index.js";
  import { api, unwrap } from "$lib/api/client";
  import type { FeedbackRating, SessionInfo } from "$lib/api/schema";
  import { uniqueId } from "$lib/id";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import { toast } from "svelte-sonner";

  /**
   * Thumbs up / thumbs down on a generation, evaluation or search result (one hit). Only logged-in, authorized
   * users can send feedback (others see disabled buttons with a tooltip). Saved targets are referenced by
   * id; unsaved results (and search hits) send a `snapshot`, with the record id or a client id as `target_id`.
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
     * buttons (h-7) they sit next to on Generate and Evaluate. */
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

  let sent = $state<{ id: string; rating: FeedbackRating } | null>(null);
  let busy = $state(false);
  const current = $derived(
    sent && sent.id === effectiveId ? sent.rating : null,
  );

  async function send(rating: FeedbackRating) {
    const id = effectiveId;
    if (!allowed || !id || busy || current === rating) return;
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
      sent = { id, rating };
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
    class={compact ? "size-6" : "size-7"}
    aria-label="Thumbs up"
    aria-pressed={current === "up"}
    disabled={disabled || !allowed || !effectiveId || busy}
    onclick={() => send("up")}
  >
    <ThumbsUpIcon class={compact ? "size-3.5" : "size-4"} />
  </Button>
  <Button
    variant={current === "down" ? "destructive" : "outline"}
    size="icon"
    class={compact ? "size-6" : "size-7"}
    aria-label="Thumbs down"
    aria-pressed={current === "down"}
    disabled={disabled || !allowed || !effectiveId || busy}
    onclick={() => send("down")}
  >
    <ThumbsDownIcon class={compact ? "size-3.5" : "size-4"} />
  </Button>
</span>
