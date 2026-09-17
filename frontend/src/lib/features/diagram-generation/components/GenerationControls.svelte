<script lang="ts">
  /**
   * @component
   * Orchestrates the input and configuration controls for diagram generation.
   * Coordinates between the prompt input and the agentic generation settings.
   *
   * @prop {string} [datasetItem] - Selected dataset item identifier for prompt construction.
   * @prop {string} [informalSpecification] - Natural language description of the target diagram.
   * @prop {string} [referenceDiagram] - Existing PlantUML code to use as a reference.
   * @prop {string} [selectedModel] - The LLM model selected for generation.
   * @prop {number} [fewshot] - Number of few-shot examples to include in the prompt.
   * @prop {boolean} [grammarPrompting] - Whether to use grammar-based prompting.
   * @prop {boolean} [grammarConstrainedDecoding] - Whether to enforce grammar during decoding.
   * @prop {boolean} [agentic] - Whether to use an agentic (iterative) generation process.
   * @prop {number} [maxIterations] - Maximum number of iterations for the agentic process.
   * @prop {boolean} [isGenerating] - Indicates if a generation process is currently active.
   * @prop {DatasetItem[]} [datasetItems] - List of available dataset items.
   * @prop {ModelOption[]} [models] - List of available model options.
   * @prop {boolean} [isCatalogLoading] - Whether the dataset or model catalogs are loading.
   * @prop {() => void | Promise<void>} onGenerate - Callback triggered to start the generation process.
   * @prop {(events: GenerationStreamEvent[]) => void} onImportStreamLog - Callback to handle imported stream logs.
   */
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