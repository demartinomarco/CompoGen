<script lang="ts">
  import * as Resizable from "$lib/components/ui/resizable/index.js";
  import type {
    ChatMessage,
    DatasetItem,
    GenerationStreamEvent,
    GenerationTrace,
    ModelOption,
  } from "../types";
  import GenerationControls from "./GenerationControls.svelte";
  import GenerationOutput from "./GenerationOutput.svelte";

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
  class="h-full min-h-0 w-full overflow-hidden rounded-xl border bg-background"
>
  <Resizable.Pane defaultSize={30} minSize={22}>
    <div class="h-full min-h-0 w-full overflow-y-auto p-4">
      <GenerationControls
        bind:datasetItem
        bind:informalSpecification
        bind:referenceDiagram
        bind:selectedModel
        bind:fewshot
        bind:grammarPrompting
        bind:grammarConstrainedDecoding
        bind:agentic
        bind:maxIterations
        {isGenerating}
        {datasetItems}
        {models}
        {isCatalogLoading}
        {onGenerate}
        {onImportStreamLog}
      />
    </div>
  </Resizable.Pane>

  <Resizable.Handle withHandle />

  <Resizable.Pane defaultSize={70} minSize={35}>
    <GenerationOutput
      {messages}
      {agentic}
      {generationTrace}
      {isGenerating}
      {generationError}
      {streamStatus}
      {maxIterations}
      bind:generatedDiagram
    />
  </Resizable.Pane>
</Resizable.PaneGroup>
