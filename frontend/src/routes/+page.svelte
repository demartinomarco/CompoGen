<script lang="ts">
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import EvaluationPanel from "$lib/features/diagram-generation/components/EvaluationPanel.svelte";
  import GenerationPanel from "$lib/features/diagram-generation/components/GenerationPanel.svelte";
  import ThemeToggle from "$lib/features/diagram-generation/components/ThemeToggle.svelte";
  import { generateDiagram } from "$lib/features/diagram-generation/api/generate-diagram";
  import { datasetItems } from "$lib/features/diagram-generation/data/dataset-items";
  import type { AgenticOutput, GenerateDiagramResponse, RawAgenticOutput } from "$lib/features/diagram-generation/types";
  import { normalizeAgenticOutput } from "$lib/features/diagram-generation/utils/agentic-output";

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

  let agenticOutput = $state<AgenticOutput | null>(null);

  $effect(() => {
    const item = datasetItems.find((item) => item.value === datasetItem);

    if (!item) return;

    informalSpecification = item.specification;
    referenceDiagram = item.referenceDiagram;
  });

  function getRawAgenticOutput(data: GenerateDiagramResponse): RawAgenticOutput | null {
    if (data.agentic_output) return data.agentic_output;
    if (data.generated) return data;

    return null;
  }

  async function handleGenerate() {
    isGenerating = true;
    generationError = "";
    generatedDiagram = "";
    agenticOutput = null;

    try {
      const data = await generateDiagram({
        datasetItem,
        selectedModel,
        fewshot,
        grammarPrompting,
        agentic,
        maxIterations,
      });

      const normalizedAgenticOutput = normalizeAgenticOutput(
        getRawAgenticOutput(data),
        data.generated_text ?? "",
      );

      agenticOutput = normalizedAgenticOutput;
      generatedDiagram =
        normalizedAgenticOutput?.finalOutput ?? data.generated_text ?? "";
    } catch (error) {
      generationError =
        error instanceof Error ? error.message : "Diagram generation failed.";
    } finally {
      isGenerating = false;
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
      />
    </Tabs.Content>

    <Tabs.Content value="evaluation">
      <EvaluationPanel />
    </Tabs.Content>
  </Tabs.Root>
</div>
