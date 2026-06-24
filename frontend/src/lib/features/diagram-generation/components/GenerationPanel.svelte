<script lang="ts">
  import type { AgenticTrace, GenerateDiagramResponse } from "../types";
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
    agenticOutput,
    isGenerating = false,
    generationError = "",
    onGenerate,
    onImportResponse,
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
    agenticOutput: AgenticTrace | null;
    onImportResponse: (response: GenerateDiagramResponse) => void;
    isGenerating?: boolean;
    generationError?: string;
    onGenerate: () => void | Promise<void>;
  } = $props();
</script>

<div class="grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
  <div class="grid gap-4">
    <InputCard
      bind:datasetItem
      bind:informalSpecification
      bind:referenceDiagram
    />

    <OutputCard
      {agentic}
      {agenticOutput}
      {isGenerating}
      {generationError}
      bind:generatedDiagram
    />
  </div>

  <div class="grid gap-4">
    <SettingsCard
      bind:selectedModel
      bind:fewshot
      bind:grammarPrompting
      bind:grammarConstrainedDecoding
      bind:agentic
      bind:maxIterations
      {isGenerating}
      {onGenerate}
    />

    <ResponseImportCard {isGenerating} {onImportResponse} />
  </div>
</div>
