<script lang="ts">
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import EvaluationPanel from "$lib/features/diagram-generation/components/EvaluationPanel.svelte";
  import GenerationPanel from "$lib/features/diagram-generation/components/GenerationPanel.svelte";
  import ThemeToggle from "$lib/features/diagram-generation/components/ThemeToggle.svelte";
  import { generateDiagram } from "$lib/features/diagram-generation/api/generate-diagram";
  import { datasetItems } from "$lib/features/diagram-generation/data/dataset-items";
  import type {
    AgenticTrace,
    GenerateDiagramResponse,
  } from "$lib/features/diagram-generation/types";

  import {
    extractDiagramText,
    toAgenticTrace,
  } from "$lib/features/diagram-generation/utils/agentic-output";

  let datasetItem = $state("bbb");
  let selectedModel = $state("Qwen3.6-27B-Q4_K_M");
  let informalSpecification = $state("");
  let referenceDiagram = $state("");
  let generatedDiagram = $state("");
  let fewshot = $state(2);
  let grammarPrompting = $state(true);
  let grammarConstrainedDecoding = $state(false);
  let agentic = $state(true);
  let maxIterations = $state(4);
  let isGenerating = $state(false);
  let generationError = $state("");

  let agenticOutput = $state<AgenticTrace | null>(null);

  $effect(() => {
    const item = datasetItems.find((item) => item.value === datasetItem);

    if (!item) return;

    informalSpecification = item.specification;
    referenceDiagram = item.referenceDiagram;
  });

  async function handleGenerate() {
    isGenerating = true;
    generationError = "";
    generatedDiagram = "";
    agenticOutput = null;

    try {
      const data: GenerateDiagramResponse = await generateDiagram({
        datasetItem,
        selectedModel,
        fewshot,
        grammarPrompting,
        agentic,
        maxIterations,
      });

      visualizeResponse(data);
    } catch (error) {
      generationError =
        error instanceof Error ? error.message : "Diagram generation failed.";
    } finally {
      isGenerating = false;
    }
  }

  function visualizeResponse(data: GenerateDiagramResponse) {
    generationError = "";

    const trace = toAgenticTrace(data);

    agenticOutput = trace;
    generatedDiagram = extractDiagramText(trace?.output ?? "");

    if (trace) {
      agentic = true;
    }
  }
</script>

<div class="mb-4 flex h-screen w-full flex-col gap-6 p-4">
  <Tabs.Root value="generation">
    <div class="mb-2 flex w-full items-center justify-between">
      <Tabs.List>
        <Tabs.Trigger value="generation">Generation</Tabs.Trigger>
        <Tabs.Trigger value="evaluation">Evaluation</Tabs.Trigger>
      </Tabs.List>

      <ThemeToggle />
    </div>

    <Tabs.Content value="generation">
      <GenerationPanel
        bind:datasetItem
        bind:informalSpecification
        bind:referenceDiagram
        bind:generatedDiagram
        bind:selectedModel
        bind:fewshot
        bind:grammarPrompting
        bind:grammarConstrainedDecoding
        bind:agentic
        bind:maxIterations
        {agenticOutput}
        {isGenerating}
        {generationError}
        onGenerate={handleGenerate}
        onImportResponse={visualizeResponse}
      />
    </Tabs.Content>

    <Tabs.Content value="evaluation">
      <EvaluationPanel />
    </Tabs.Content>
  </Tabs.Root>
</div>
