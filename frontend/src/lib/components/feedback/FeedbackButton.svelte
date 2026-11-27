<script lang="ts">
  import * as Popover from "$lib/components/ui/popover/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { api, unwrap } from "$lib/api/client";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";
  import type { FeedbackRating, SessionInfo } from "$lib/api/schema";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import MessageSquareIcon from "@lucide/svelte/icons/message-square";
  import { toast } from "svelte-sonner";

  /**
   * 👍/👎 + comment on a generation or evaluation. Logged-out users are asked to log in; users not yet
   * authorized are told they can't save (feedback counts as saving, PLAN §5).
   * Saved targets are referenced by id; unsaved results send a `snapshot` (M5 gateway), with the
   * transient record id or a client id as `target_id`.
   */
  let {
    session,
    targetType,
    targetId,
    snapshot = null,
    disabled = false,
  }: {
    session: SessionInfo;
    targetType: "generation" | "evaluation";
    /** Id of the saved target (no snapshot sent). */
    targetId: string | null | undefined;
    /** The unsaved result (GenerationRecord / EvaluationReport), used when `targetId` is not set. */
    snapshot?: Record<string, unknown> | null;
    disabled?: boolean;
  } = $props();

  const effectiveId = $derived.by(() => {
    if (targetId) return targetId;
    if (!snapshot) return null;
    const id = snapshot.id;
    return typeof id === "string" && id ? id : crypto.randomUUID();
  });

  let open = $state(false);
  let rating = $state<FeedbackRating | null>(null);
  let comment = $state("");
  let busy = $state(false);
  let sentFor = $state<string | null>(null);

  function onOpenChange(next: boolean) {
    if (next && !session.user) {
      authDialog.show("login", "Log in to give feedback.");
      open = false;
      return;
    }
    if (next && !session.can_save) {
      toast.info(
        "Your account is waiting for authorization: feedback is disabled until then.",
      );
      open = false;
      return;
    }
    open = next;
  }

  async function send() {
    if (!rating || !effectiveId) return;
    busy = true;
    try {
      unwrap(
        await api.POST("/v1/feedback", {
          body: {
            target_type: targetType,
            target_id: effectiveId,
            rating,
            comment: comment.trim() || null,
            snapshot: targetId ? null : snapshot,
          },
        }),
      );
      toast.success("Thanks for the feedback");
      sentFor = effectiveId;
      open = false;
      comment = "";
      rating = null;
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      busy = false;
    }
  }
</script>

<Popover.Root {open} {onOpenChange}>
  <Popover.Trigger>
    {#snippet child({ props })}
      <Button
        {...props}
        variant="outline"
        size="sm"
        class="gap-1.5"
        disabled={disabled || !effectiveId}
      >
        <MessageSquareIcon class="size-4" />
        {sentFor && sentFor === effectiveId ? "Feedback sent" : "Feedback"}
      </Button>
    {/snippet}
  </Popover.Trigger>
  <Popover.Content class="w-72" align="end">
    <div class="grid gap-3">
      <p class="text-sm font-medium">Is this {targetType} useful?</p>
      <div class="flex gap-2">
        <Button
          variant={rating === "up" ? "default" : "outline"}
          size="sm"
          class="flex-1 gap-1.5"
          aria-pressed={rating === "up"}
          onclick={() => (rating = "up")}
        >
          <ThumbsUpIcon class="size-4" /> Good
        </Button>
        <Button
          variant={rating === "down" ? "destructive" : "outline"}
          size="sm"
          class="flex-1 gap-1.5"
          aria-pressed={rating === "down"}
          onclick={() => (rating = "down")}
        >
          <ThumbsDownIcon class="size-4" /> Bad
        </Button>
      </div>
      <Textarea
        bind:value={comment}
        placeholder="Comment (optional)"
        rows={3}
        aria-label="Comment"
      />
      <Button size="sm" disabled={!rating || busy} onclick={send}>Send</Button>
    </div>
  </Popover.Content>
</Popover.Root>
