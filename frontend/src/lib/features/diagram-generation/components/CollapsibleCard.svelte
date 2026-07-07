<script lang="ts">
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

  let openItems = $state<string[]>(defaultOpen ? [value] : []);
</script>

<Accordion.Root type="multiple" bind:value={openItems} class="w-full">
  <Accordion.Item value={value} class="border-0">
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
