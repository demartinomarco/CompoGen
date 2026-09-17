<script lang="ts">
  /**
   * @component
   * Main page for the Component Diagram Generator.
   *
   * This component serves as the central orchestration layer for the diagram generation feature.
   * It manages the global state for prompt specifications, model selection, and the 
   * streaming response lifecycle from the backend API. It provides a responsive layout
   * with a consolidated panel for desktop and a tabbed interface for mobile.
   */
  import { onMount } from "svelte";

  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import EvaluationPanel from "$lib/features/diagram-generation/components/EvaluationPanel.svelte";
  import GenerationControls from "$lib/features/diagram-generation/components/GenerationControls.svelte";
  import GenerationOutput from "$lib/features/diagram-generation/components/GenerationOutput.svelte";
  import GenerationPanel from "$lib/features/diagram-generation/components/GenerationPanel.svelte";
  import ThemeToggle from "$lib/features/diagram-generation/components/ThemeToggle.svelte";
  import {
    loadAvailableModels,
    loadDatasetItems,
  } from "$lib/features/diagram-generation/api/catalog";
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
  let mobileTab = $state("input");
  let outputScrollKey = $state(0);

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

  $effect(() => {
    if (mobileTab === "output") {
      outputScrollKey = Date.now();
    }
  });

  /**
   * Loads available models and dataset items from the catalog API.
   * Sets default selections if none are currently active.
   * 
   * @returns {Promise<void>}
   */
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

      if (
        !selectedModel ||
        !loadedModels.some((model) => model.value === selectedModel)
      ) {
        selectedModel = loadedModels[0]?.value ?? "";
      }

      if (
        !datasetItem ||
        !loadedDatasetItems.some((item) => item.value === datasetItem)
      ) {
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

  /**
   * Initiates the diagram generation process.
   * Aborts any existing generation requests and streams events from the backend.
   * 
   * @returns {Promise<void>}
   */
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
          grammarConstrainedDecoding,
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

  /**
   * Specialized generation trigger for mobile view.
   * Switches the tab to 'output' before starting generation.
   * 
   * @returns {Promise<void>}
   */
  function handleMobileGenerate() {
    mobileTab = "output";
    outputScrollKey = Date.now();
    return handleGenerate();
  }

  /**
   * Restores the generation state from a log of stream events.
   * 
   * @param {GenerationStreamEvent[]} events - The sequence of events to replay.
   */
  function handleImportStreamLog(events: GenerationStreamEvent[]) {
    const importedState = reduceGenerationEvents(events);
    syncFromState(importedState);
    isGenerating = false;
    agentic = importedState.trace.steps.length > 0;
  }

  /**
   * Resets the generation state to default values.
   * 
   * @param {string} [statusMessage="Ready"] - The initial status message to display.
   */
  function resetGenerationState(statusMessage = "Ready") {
    const nextState = createGenerationState();
    nextState.statusMessage = statusMessage;
    syncFromState(nextState);
    generatedDiagram = "";
  }

  /**
   * Processes a single streaming event and updates the global state.
   * 
   * @param {GenerationStreamEvent} event - The event received from the stream.
   */
  function applyStreamEvent(event: GenerationStreamEvent) {
    syncFromState(applyGenerationEvent(generationState, event));
  }

  /**
   * Synchronizes individual reactive state variables from a GenerationState object.
   * Extracts the final diagram text from the trace output if present.
   * 
   * @param {GenerationState} nextState - The state object to sync from.
   */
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

<div
  class="flex h-dvh w-full flex-col gap-3 overflow-hidden p-3 md:gap-4 md:p-4"
>
  <!-- DESKTOP VIEW (Hidden on mobile, block on md screens and up) -->
  <div class="hidden md:flex flex-col min-h-0 flex-1">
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
  </div>

  <!-- MOBILE VIEW (Visible on mobile, hidden on md screens and up) -->
  <div class="flex md:hidden flex-col min-h-0 flex-1">
    <Tabs.Root bind:value={mobileTab} class="flex min-h-0 flex-1 flex-col">
      <div class="mb-2 flex w-full shrink-0 items-center gap-2">
        <Tabs.List class="grid w-full grid-cols-2">
          <Tabs.Trigger value="input">Input</Tabs.Trigger>
          <Tabs.Trigger value="output">Output</Tabs.Trigger>
        </Tabs.List>
        <ThemeToggle />
      </div>

      <Tabs.Content value="input" class="min-h-0 flex-1">
        <div class="h-full w-full overflow-y-auto overflow-x-visible p-px">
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
            onGenerate={handleMobileGenerate}
            onImportStreamLog={handleImportStreamLog}
          />
        </div>
      </Tabs.Content>

      <Tabs.Content value="output" class="min-h-0 flex-1 overflow-hidden">
        <GenerationOutput
          {messages}
          {agentic}
          {generationTrace}
          {isGenerating}
          {generationError}
          {streamStatus}
          {maxIterations}
          scrollKey={outputScrollKey}
          bind:generatedDiagram
        />
      </Tabs.Content>
    </Tabs.Root>
  </div>
</div>
