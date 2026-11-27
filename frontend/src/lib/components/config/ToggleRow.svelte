<script lang="ts">
  import { Switch } from "$lib/components/ui/switch/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import InfoIcon from "@lucide/svelte/icons/info";
  import type { FieldState } from "$lib/config/constraints";

  /** A labelled switch that explains, on hover/focus, why it is disabled. */
  let {
    id,
    label,
    hint,
    checked = $bindable(false),
    state = { disabled: false },
    onchange,
  }: {
    id: string;
    label: string;
    hint?: string;
    checked?: boolean;
    state?: FieldState;
    onchange?: (value: boolean) => void;
  } = $props();
</script>

<div class="flex items-center justify-between gap-3 py-1.5">
  <div class="flex min-w-0 items-center gap-1.5">
    <Label
      for={id}
      class="text-sm {state.disabled ? 'text-muted-foreground' : ''}"
      >{label}</Label
    >
    {#if state.disabled && state.reason}
      <Tooltip.Root>
        <Tooltip.Trigger>
          {#snippet child({ props })}
            <button
              {...props}
              type="button"
              class="text-muted-foreground hover:text-foreground"
              aria-label="Why is {label} disabled?"
            >
              <InfoIcon class="size-3.5" />
            </button>
          {/snippet}
        </Tooltip.Trigger>
        <Tooltip.Content class="max-w-64">{state.reason}</Tooltip.Content>
      </Tooltip.Root>
    {:else if hint}
      <Tooltip.Root>
        <Tooltip.Trigger>
          {#snippet child({ props })}
            <button
              {...props}
              type="button"
              class="text-muted-foreground/70 hover:text-foreground"
              aria-label="About {label}"
            >
              <InfoIcon class="size-3.5" />
            </button>
          {/snippet}
        </Tooltip.Trigger>
        <Tooltip.Content class="max-w-64">{hint}</Tooltip.Content>
      </Tooltip.Root>
    {/if}
  </div>
  <Switch
    {id}
    bind:checked
    disabled={state.disabled}
    onCheckedChange={(v) => onchange?.(v)}
    aria-describedby={state.disabled ? `${id}-reason` : undefined}
  />
  {#if state.disabled && state.reason}
    <span id="{id}-reason" class="sr-only">{state.reason}</span>
  {/if}
</div>
