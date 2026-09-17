<script lang="ts">
  /**
   * @component
   * Layout component that organizes the diagram generation interface into a resizable split-view.
   * It coordinates the input controls and the output visualization/logs.
   *
   * @prop {string} [datasetItem] - Bound identifier for the current dataset item.
   * @prop {string} [informalSpecification] - Bound natural language specification for the diagram.
   * @prop {string} [referenceDiagram] - Bound PlantUML code used as a reference.
   * @prop {string} [generatedDiagram] - Bound resulting PlantUML code from generation.
   * @prop {string} [selectedModel] - Bound identifier of the LLM model being used.
   * @prop {number} [fewshot] - Bound count of few-shot examples to include in the prompt.
   * @prop {boolean} [grammarPrompting] - Bound flag to enable grammar-based prompting.
   * @prop {boolean} [grammarConstrainedDecoding] - Bound flag to enable constrained decoding.
   * @prop {boolean} [agentic] - Bound flag to enable the agentic generation loop.
   * @prop {number} [maxIterations] - Bound limit for agentic iterations.
   * @prop {ChatMessage[]} messages - List of chat messages/logs from the generation process.
   * @prop {GenerationTrace | null} generationTrace - Detailed trace of the agentic execution.
   * @prop {boolean} [isGenerating] - Indicates if the generation process is currently active.
   * @prop {string} [generationError] - Error message if the generation failed.
   * @prop {string} [streamStatus] - Human-readable status of the current API stream.
   * @prop {DatasetItem[]} [datasetItems] - List of available dataset items for selection.
   * @prop {ModelOption[]} [models] - List of available LLM models for selection.
   * @prop {boolean} [isCatalogLoading] - Indicates if the dataset/model catalog is loading.
   * @prop {() => void | Promise<void>} onGenerate - Callback function to initiate generation.
   * @prop {(events: GenerationStreamEvent[]) => void} onImportStreamLog - Callback to process imported stream logs.
   */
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
    /** Bound identifier for the current dataset item */
    datasetItem: string;
    /** Bound natural language specification for the diagram */
    informalSpecification: string;
    /** Bound PlantUML code used as a reference */
    referenceDiagram: string;
    /** Bound resulting PlantUML code from generation */
    generatedDiagram: string;
    /** Bound identifier of the LLM model being used */
    selectedModel: string;
    /** Bound count of few-shot examples to include in the prompt */
    fewshot: number;
    /** Bound flag to enable grammar-based prompting */
    grammarPrompting: boolean;
    /** Bound flag to enable constrained decoding */
    grammarConstrainedDecoding: boolean;
    /** Bound flag to enable the agentic generation loop */
    agentic: boolean;
    /** Bound limit for agentic iterations */
    maxIterations: number;
    /** List of chat messages/logs from the generation process */
    messages: ChatMessage[];
    /** Detailed trace of the agentic execution */
    generationTrace: GenerationTrace | null;
    /** Callback to process imported stream logs */
    onImportStreamLog: (events: GenerationStreamEvent[]) => void;
    /** Indicates if the generation process is currently active */
    isGenerating?: boolean;
    /** Error message if the generation failed */
    generationError?: string;
    /** Human-readable status of the current API stream */
    streamStatus?: string;
    /** List of available dataset items for selection */
    datasetItems?: DatasetItem[];
    /** List of available LLM models for selection */
    models?: ModelOption[];
    /** Indicates if the dataset/model catalog is loading */
    isCatalogLoading?: boolean;
    /** Callback function to initiate generation */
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