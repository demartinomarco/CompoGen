<script lang="ts">
  import { onMount } from "svelte";

  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import EvaluationPanel from "$lib/features/diagram-generation/components/EvaluationPanel.svelte";
  import GenerationPanel from "$lib/features/diagram-generation/components/GenerationPanel.svelte";
  import ThemeToggle from "$lib/features/diagram-generation/components/ThemeToggle.svelte";
  import { loadAvailableModels, loadDatasetItems } from "$lib/features/diagram-generation/api/catalog";
  import { streamGenerateDiagram } from "$lib/features/diagram-generation/api/generate-diagram";
  import type {
    ChatMessage,
    DatasetItem,
    GenerationState,
    GenerationStreamEvent,
    GenerationTrace,
    ModelOption,
  } from "$lib/features/diagram-generation/types";
  import {
    applyGenerationEvent,
    createGenerationState,
    extractDiagramText,
    reduceGenerationEvents,
  } from "$lib/features/diagram-generation/utils/generation-stream";

  let datasetItem = $state("");
  let selectedModel = $state("");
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
  let streamStatus = $state("Loading models and dataset items...");
  let isCatalogLoading = $state(true);

  let datasetItems = $state<DatasetItem[]>([]);
  let models = $state<ModelOption[]>([]);
  let messages = $state<ChatMessage[]>([]);
  let generationTrace = $state<GenerationTrace | null>(null);
  let generationState = $state<GenerationState>(createGenerationState());
  let abortController = $state<AbortController | null>(null);

  onMount(() => {
    void loadCatalog();
  });

  $effect(() => {
    const item = datasetItems.find((item) => item.value === datasetItem);
    if (!item) return;
    informalSpecification = item.specification;
    referenceDiagram = item.referenceDiagram;
  });

  async function loadCatalog() {
    isCatalogLoading = true;
    generationError = "";

    try {
      const [loadedModels, loadedDatasetItems] = await Promise.all([
        loadAvailableModels(),
        loadDatasetItems(),
      ]);

      models = loadedModels;
      datasetItems = loadedDatasetItems;

      if (!selectedModel || !loadedModels.some((model) => model.value === selectedModel)) {
        selectedModel = loadedModels[0]?.value ?? "";
      }

      if (!datasetItem || !loadedDatasetItems.some((item) => item.value === datasetItem)) {
        datasetItem = loadedDatasetItems[0]?.value ?? "";
      }

      streamStatus = "Ready";
    } catch (error) {
      generationError =
        error instanceof Error ? error.message : "Failed to load catalog data.";
      streamStatus = "Catalog loading failed";
    } finally {
      isCatalogLoading = false;
    }
  }

  async function handleGenerate() {
    abortController?.abort();
    abortController = new AbortController();

    resetGenerationState("Connecting to generation stream...");
    isGenerating = true;

    try {
      await streamGenerateDiagram(
        {
          datasetItem,
          selectedModel,
          models,
          fewshot,
          grammarPrompting,
          agentic,
          maxIterations,
        },
        {
          onEvent: applyStreamEvent,
        },
        abortController.signal,
      );
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        generationError = "Generation was cancelled.";
      } else {
        generationError =
          error instanceof Error ? error.message : "Diagram generation failed.";
      }
      streamStatus = "Generation failed";
    } finally {
      isGenerating = false;
      abortController = null;
    }
  }

  function handleImportStreamLog(events: GenerationStreamEvent[]) {
    const importedState = reduceGenerationEvents(events);
    syncFromState(importedState);
    isGenerating = false;
    agentic = importedState.trace.steps.length > 0;
  }

  function resetGenerationState(statusMessage = "Ready") {
    const nextState = createGenerationState();
    nextState.statusMessage = statusMessage;
    syncFromState(nextState);
    generatedDiagram = "";
  }

  function applyStreamEvent(event: GenerationStreamEvent) {
    syncFromState(applyGenerationEvent(generationState, event));
  }

  function syncFromState(nextState: GenerationState) {
    generationState = nextState;
    messages = nextState.messages;
    generationTrace = nextState.trace;
    generationError = nextState.error;
    streamStatus = nextState.statusMessage;

    generatedDiagram = nextState.trace.output
      ? extractDiagramText(nextState.trace.output)
      : "";
  }
</script>

<div class="flex h-screen w-full flex-col gap-4 p-4 overflow-hidden">
  <Tabs.Root value="generation" class="flex flex-col h-full">
    <div class="mb-2 flex w-full items-center justify-between shrink-0">
      <Tabs.List>
        <Tabs.Trigger value="generation">Generation</Tabs.Trigger>
        <Tabs.Trigger value="evaluation">Evaluation</Tabs.Trigger>
      </Tabs.List>
      <ThemeToggle />
    </div>

    <Tabs.Content value="generation" class="flex-1 min-h-0 overflow-hidden">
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
        {datasetItems}
        {models}
        {isCatalogLoading}
        {messages}
        {generationTrace}
        {isGenerating}
        {generationError}
        {streamStatus}
        onGenerate={handleGenerate}
        onImportStreamLog={handleImportStreamLog}
      />
    </Tabs.Content>

    <Tabs.Content value="evaluation" class="flex-1 min-h-0 overflow-hidden">
      <EvaluationPanel />
    </Tabs.Content>
  </Tabs.Root>
</div>
