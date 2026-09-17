<script lang="ts">
  /**
   * @component
   * A collapsible card component that combines an Accordion and a Card.
   * Used to organize content into expandable sections with a title, optional description, and optional footer.
   *
   * @prop {string} value - Unique identifier for the accordion item.
   * @prop {string} title - The heading displayed on the card trigger.
   * @prop {string} [description] - Optional sub-text displayed below the title.
   * @prop {boolean} [defaultOpen=false] - Whether the card should be expanded by default.
   * @prop {Snippet} [children] - The main content to render when the card is expanded.
   * @prop {Snippet} [footer] - Optional content to render at the bottom of the expanded content.
   */
  import type { Snippet } from "svelte";

  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import * as Card from "$lib/components/ui/card/index.js";

  let {
    value,
    title,
    description,
    defaultOpen = false,
    children,
    footer,
  }: {
    value: string;
    title: string;
    description?: string;
    defaultOpen?: boolean;
    children?: Snippet;
    footer?: Snippet;
  } = $props();

  /** Reactive state tracking which accordion items are open */
  let openItems = $state<string[]>(defaultOpen ? [value] : []);
</script>

<Accordion.Root type="multiple" bind:value={openItems} class="w-full">
  <Accordion.Item {value} class="border-0">
    <Card.Root class="gap-0 py-0">
      <Accordion.Trigger class="rounded-xl px-4 py-4 hover:no-underline">
        <div class="grid gap-1 pr-4 text-left">
          <Card.Title>{title}</Card.Title>
          {#if description}
            <Card.Description>{description}</Card.Description>
          {/if}
        </div>
      </Accordion.Trigger>

      <Accordion.Content class="pb-0">
        <Card.Content class="grid gap-6 pb-4">
          {@render children?.()}
        </Card.Content>

        {#if footer}
          <Card.Footer>
            {@render footer()}
          </Card.Footer>
        {/if}
      </Accordion.Content>
    </Card.Root>
  </Accordion.Item>
</Accordion.Root>