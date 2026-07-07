<script lang="ts">
  import * as Resizable from "$lib/components/ui/resizable/index.js";
  import type {
    ChatMessage,
    DatasetItem,
    GenerationStreamEvent,
    GenerationTrace,
    ModelOption,
  } from "../types";
  import ResponseImportCard from "./ResponseImportCard.svelte";
  import InputCard from "./InputCard.svelte";
  import OutputCard from "./OutputCard.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  let {
    datasetItem = $bindable(""),
    informalSpecification = $bindable(""),
    referenceDiagram = $bindable(""),
    generatedDiagram = $bindable(""),
    selectedModel = $bindable("Qwen3.6-27B-Q4_K_M"),
    fewshot = $bindable(2),
    grammarPrompting = $bindable(true),
    grammarConstrainedDecoding = $bindable(false),
    agentic = $bindable(true),
    maxIterations = $bindable(4),
    messages = [],
    generationTrace,
    isGenerating = false,
    generationError = "",
    streamStatus = "Ready",
    datasetItems = [],
    models = [],
    isCatalogLoading = false,
    onGenerate,
    onImportStreamLog,
  }: {
    datasetItem: string;
    informalSpecification: string;
    referenceDiagram: string;
    generatedDiagram: string;
    selectedModel: string;
    fewshot: number;
    grammarPrompting: boolean;
    grammarConstrainedDecoding: boolean;
    agentic: boolean;
    maxIterations: number;
    messages: ChatMessage[];
    generationTrace: GenerationTrace | null;
    onImportStreamLog: (events: GenerationStreamEvent[]) => void;
    isGenerating?: boolean;
    generationError?: string;
    streamStatus?: string;
    datasetItems?: DatasetItem[];
    models?: ModelOption[];
    isCatalogLoading?: boolean;
    onGenerate: () => void | Promise<void>;
  } = $props();
</script>

<Resizable.PaneGroup
  direction="horizontal"
  class="h-full w-full rounded-xl border bg-background overflow-hidden"
>
  <Resizable.Pane defaultSize={30} minSize={20}>
    <div class="h-full w-full overflow-y-auto p-4">
      <div class="flex flex-col gap-4 pb-4">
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
        <ResponseImportCard {isGenerating} {onImportStreamLog} />
      </div>
    </div>
  </Resizable.Pane>

  <Resizable.Handle withHandle />

  <Resizable.Pane defaultSize={70}>
    <div class="h-full w-full overflow-y-auto bg-muted/20 p-4">
      <OutputCard
        {messages}
        {agentic}
        {generationTrace}
        {isGenerating}
        {generationError}
        {streamStatus}
        {maxIterations}
        bind:generatedDiagram
      />
    </div>
  </Resizable.Pane>
</Resizable.PaneGroup>
