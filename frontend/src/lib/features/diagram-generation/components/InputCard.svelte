<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";

  import type { DatasetItem } from "../types";
  import DatasetSelect from "./DatasetSelect.svelte";

  let {
    datasetItem = $bindable(""),
    informalSpecification = $bindable(""),
    referenceDiagram = $bindable(""),
    datasetItems = [],
    isDatasetLoading = false,
  }: {
    datasetItem: string;
    informalSpecification: string;
    referenceDiagram: string;
    datasetItems?: DatasetItem[];
    isDatasetLoading?: boolean;
  } = $props();
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Input</Card.Title>
    <Card.Description>
      Select an item from the dataset, modify it, or write your own input from
      scratch.
    </Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-6">
    <DatasetSelect
      bind:value={datasetItem}
      items={datasetItems}
      isLoading={isDatasetLoading}
    />

    <div class="grid gap-3">
      <Label for="informal-specification">Informal specification</Label>
      <Textarea
        id="informal-specification"
        bind:value={informalSpecification}
        class="min-h-36"
        placeholder="Describe the system, behavior, or diagram you want to generate."
      />
    </div>

    <div class="grid gap-3">
      <Label for="reference-diagram">Reference diagram</Label>
      <Textarea
        id="reference-diagram"
        bind:value={referenceDiagram}
        class="min-h-32"
        placeholder="Describe the structure, entities, relationships, or flow of the reference diagram."
      />
    </div>
  </Card.Content>
</Card.Root>
