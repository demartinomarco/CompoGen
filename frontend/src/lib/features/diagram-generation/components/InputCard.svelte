<script lang="ts">
  /**
   * @component
   * Card component for providing the necessary inputs to generate a diagram.
   * It includes a dataset item selector, a field for informal specifications,
   * and a field for a reference diagram.
   *
   * @prop {string} [datasetItem=""] - The currently selected item from the dataset.
   * @prop {string} [informalSpecification=""] - The user's natural language description of the target diagram.
   * @prop {string} [referenceDiagram=""] - The structural description or code of a reference diagram.
   * @prop {DatasetItem[]} [datasetItems=[]] - The list of available dataset items for selection.
   * @prop {boolean} [isDatasetLoading=false] - Loading state of the dataset items.
   */
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";

  import type { DatasetItem } from "../types";
  import CollapsibleCard from "./CollapsibleCard.svelte";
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

<CollapsibleCard
  value="input"
  title="Input"
  description="Select an item from the dataset."
>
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
      class="min-h-36 max-h-72 resize-y overflow-y-auto"
      placeholder="Describe the system, behavior, or diagram you want to generate."
    />
  </div>

  <div class="grid gap-3">
    <Label for="reference-diagram">Reference diagram</Label>
    <Textarea
      id="reference-diagram"
      bind:value={referenceDiagram}
      class="min-h-32 max-h-72 resize-y overflow-auto whitespace-pre font-mono text-sm"
      placeholder="Describe the structure, entities, relationships, or flow of the reference diagram."
      wrap="off"
    />
  </div>
</CollapsibleCard>
