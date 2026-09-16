<script lang="ts">
  import type {
    DatasetItem,
    GenerationStreamEvent,
    ModelOption,
  } from "../types";
  import InputCard from "./InputCard.svelte";
  import ResponseImportCard from "./ResponseImportCard.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  let {
    datasetItem = $bindable(""),
    informalSpecification = $bindable(""),
    referenceDiagram = $bindable(""),
    selectedModel = $bindable("Qwen3.6-27B-Q4_K_M"),
    fewshot = $bindable(2),
    grammarPrompting = $bindable(true),
    grammarConstrainedDecoding = $bindable(false),
    agentic = $bindable(true),
    maxIterations = $bindable(4),
    isGenerating = false,
    datasetItems = [],
    models = [],
    isCatalogLoading = false,
    onGenerate,
    onImportStreamLog,
  }: {
    datasetItem: string;
    informalSpecification: string;
    referenceDiagram: string;
    selectedModel: string;
    fewshot: number;
    grammarPrompting: boolean;
    grammarConstrainedDecoding: boolean;
    agentic: boolean;
    maxIterations: number;
    isGenerating?: boolean;
    datasetItems?: DatasetItem[];
    models?: ModelOption[];
    isCatalogLoading?: boolean;
    onGenerate: () => void | Promise<void>;
    onImportStreamLog: (events: GenerationStreamEvent[]) => void;
  } = $props();
</script>

<div class="flex min-h-0 w-full flex-col gap-4">
  <InputCard
    bind:datasetItem
    bind:informalSpecification
    bind:referenceDiagram
    {datasetItems}
    isDatasetLoading={isCatalogLoading}
  />

  <SettingsCard
    bind:selectedModel
    bind:fewshot
    bind:grammarPrompting
    bind:grammarConstrainedDecoding
    bind:agentic
    bind:maxIterations
    {isGenerating}
    {models}
    isModelsLoading={isCatalogLoading}
    {onGenerate}
  />

  <!-- <ResponseImportCard {isGenerating} {onImportStreamLog} /> -->
</div>
