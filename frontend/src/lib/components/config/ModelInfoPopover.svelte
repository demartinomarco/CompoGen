<script lang="ts">
  import * as Popover from "$lib/components/ui/popover/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import InfoIcon from "@lucide/svelte/icons/info";
  import type { ModelCapabilities } from "$lib/api/schema";
  import { modelDisplayName } from "$lib/config/constraints";

  // The model facts that used to sit as an always-visible detail line under the
  // selector (host · location · context, notes) now live behind this toggle, next
  // to the model name, together with quantization and the capability flags.
  let { model }: { model: ModelCapabilities | null | undefined } = $props();

  const chips =
    "rounded border px-1 py-px font-mono text-[10px] tracking-wide text-muted-foreground uppercase";
</script>

{#if model}
  {@const m = model}
  <Popover.Root>
    <Popover.Trigger>
      {#snippet child({ props })}
        <Button
          {...props}
          variant="ghost"
          size="icon"
          class="text-muted-foreground hover:text-foreground size-7"
        >
          <InfoIcon class="size-4" />
          <span class="sr-only">Model information</span>
        </Button>
      {/snippet}
    </Popover.Trigger>
    <Popover.Content align="end" side="bottom" class="w-80">
      <div class="grid gap-2 text-xs">
        <div class="grid gap-0.5">
          <p class="text-sm font-medium">{modelDisplayName(m)}</p>
          <p class="font-mono text-muted-foreground">{m.model}</p>
        </div>
        <p class="text-muted-foreground">
          {m.model_host} · {m.location}
          {#if m.context_size}
            · {Math.round(m.context_size / 1024)}k context
          {/if}
        </p>
        {#if m.quantization}
          <p class="text-muted-foreground">
            Quantization <span class="font-mono text-foreground"
              >{m.quantization}</span
            >
          </p>
        {/if}
        <div class="flex flex-wrap items-center gap-1">
          {#if m.embedding}
            <span class={chips}>embedding</span>
          {:else}
            {#if m.supports_system_prompt}
              <span class={chips} title="Supports system prompts">sys</span>
            {/if}
            {#if m.supports_thinking}
              <span class={chips} title="Supports thinking">think</span>
            {/if}
            {#if m.supports_tools}
              <span class={chips} title="Supports tool calls">tools</span>
            {/if}
            {#if m.supports_gcd}
              <span class={chips} title="Grammar-constrained decoding">gcd</span
              >
            {/if}
            {#each m.prompt_formats as fmt (fmt)}
              <span class={chips}>{fmt}</span>
            {/each}
          {/if}
          {#if m.unverified}
            <Badge variant="outline" class="text-amber-700 dark:text-amber-400"
              >unverified</Badge
            >
          {/if}
        </div>
        {#if m.notes}
          <p class="wrap-anywhere text-muted-foreground">{m.notes}</p>
        {/if}
      </div>
    </Popover.Content>
  </Popover.Root>
{/if}
