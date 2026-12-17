<script lang="ts">
  import { mode } from "mode-watcher";
  import {
    Toaster as Sonner,
    type ToasterProps as SonnerProps,
  } from "svelte-sonner";
  import SpinnerIcon from "phosphor-svelte/lib/Spinner";
  import CheckCircleIcon from "phosphor-svelte/lib/CheckCircle";
  import XCircleIcon from "phosphor-svelte/lib/XCircle";
  import InfoIcon from "phosphor-svelte/lib/Info";
  import WarningIcon from "phosphor-svelte/lib/Warning";

  let { ...restProps }: SonnerProps = $props();
</script>

<Sonner
  theme={mode.current}
  class="toaster group"
  style="--normal-bg: var(--color-popover); --normal-text: var(--color-popover-foreground); --normal-border: var(--color-border);"
  toastOptions={{
    classes: {
      toast: "cn-toast",
      // F1 (audit 2026-12-16): 24px close target (sonner default is 20px);
      // the sizing rule lives in layout.css.
      closeButton: "cn-toast-close",
    },
  }}
  {...restProps}
>
  {#snippet loadingIcon()}
    <SpinnerIcon class="size-4 animate-spin text-muted-foreground" />
  {/snippet}
  {#snippet successIcon()}
    <CheckCircleIcon class="size-4 text-green-600 dark:text-green-400" />
  {/snippet}
  {#snippet errorIcon()}
    <XCircleIcon class="size-4 text-destructive" />
  {/snippet}
  {#snippet infoIcon()}
    <InfoIcon class="size-4 text-blue-600 dark:text-blue-400" />
  {/snippet}
  {#snippet warningIcon()}
    <WarningIcon class="size-4 text-amber-600 dark:text-amber-400" />
  {/snippet}
</Sonner>
