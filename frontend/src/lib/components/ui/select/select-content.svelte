<script lang="ts">
  import { Select as SelectPrimitive } from "bits-ui";
  import SelectPortal from "./select-portal.svelte";
  import SelectScrollUpButton from "./select-scroll-up-button.svelte";
  import SelectScrollDownButton from "./select-scroll-down-button.svelte";
  import { cn, type WithoutChild } from "$lib/utils.js";
  import type { ComponentProps } from "svelte";
  import type { WithoutChildrenOrChild } from "$lib/utils.js";

  let {
    ref = $bindable(null),
    class: className,
    sideOffset = 4,
    portalProps,
    children,
    preventScroll = true,
    /**
     * Pin the list to the trigger's width (default, C10): long option labels
     * then truncate instead of widening the popover past the trigger. Set it
     * to `false` for compact popovers whose options are short (the /data
     * page-size select): the list then sizes to its content, so items stay on
     * one line and no bare popover background shows beside a narrow list.
     */
    anchorWidth = true,
    ...restProps
  }: WithoutChild<SelectPrimitive.ContentProps> & {
    portalProps?: WithoutChildrenOrChild<ComponentProps<typeof SelectPortal>>;
    anchorWidth?: boolean;
  } = $props();
</script>

<SelectPortal {...portalProps}>
  <SelectPrimitive.Content
    bind:ref
    {sideOffset}
    {preventScroll}
    data-slot="select-content"
    class={cn(
      "bg-popover text-popover-foreground data-open:animate-in data-closed:animate-out data-closed:fade-out-0 data-open:fade-in-0 data-closed:zoom-out-95 data-open:zoom-in-95 data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 ring-foreground/10 min-w-36 rounded-lg shadow-md ring-1 duration-100 data-[side=inline-start]:slide-in-from-right-2 data-[side=inline-end]:slide-in-from-left-2 relative isolate z-50 max-h-(--bits-select-content-available-height) overflow-x-hidden overflow-y-auto",
      className,
    )}
    {...restProps}
  >
    <SelectScrollUpButton />
    <SelectPrimitive.Viewport
      class={cn(
        // C10: fixed to the anchor width (not just a min) so long option
        // labels cannot widen the list past the trigger; rows truncate.
        // `anchorWidth={false}` lets the list size to its content instead.
        "h-(--bits-select-anchor-height) scroll-my-1",
        anchorWidth ? "w-(--bits-select-anchor-width)" : "w-auto",
      )}
    >
      {@render children?.()}
    </SelectPrimitive.Viewport>
    <SelectScrollDownButton />
  </SelectPrimitive.Content>
</SelectPortal>
