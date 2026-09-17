<script lang="ts">
  /**
   * @component
   * Configuration card for diagram generation settings.
   * Provides controls for model selection, prompting strategy, and execution mode.
   *
   * @prop {string} [selectedModel="Qwen3.6-27B-Q4_K_M"] - The currently selected AI model identifier.
   * @prop {number} [fewshot=2] - Number of few-shot examples to include in the prompt.
   * @prop {boolean} [grammarPrompting=true] - Whether to use grammar-based prompting.
   * @prop {boolean} [grammarConstrainedDecoding=false] - Whether to enforce grammar during decoding.
   * @prop {boolean} [agentic=true] - Whether to use the agentic loop for generation.
   * @prop {number} [maxIterations=4] - Maximum number of iterations for the agentic loop.
   * @prop {boolean} [isGenerating=false] - Loading state indicating if generation is in progress.
   * @prop {ModelOption[]} [models=[]] - List of available model options.
   * @prop {boolean} [isModelsLoading=false] - Loading state for the models list.
   * @prop {() => void | Promise<void>} onGenerate - Callback triggered to start the generation process.
   */
  import Send from "@tabler/icons-svelte/icons/send";

  import * as RadioGroup from "$lib/components/ui/radio-group/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input";
  import { Label } from "$lib/components/ui/label";
  import { Slider } from "$lib/components/ui/slider";
  import { Switch } from "$lib/components/ui/switch";

  import type { ModelOption } from "../types";
  import CollapsibleCard from "./CollapsibleCard.svelte";
  import ModelSelect from "./ModelSelect.svelte";

  let {
    selectedModel = $bindable("Qwen3.6-27B-Q4_K_M"),
    fewshot = $bindable(2),
    grammarPrompting = $bindable(true),
    grammarConstrainedDecoding = $bindable(false),
    agentic = $bindable(true),
    maxIterations = $bindable(4),
    isGenerating = false,
    models = [],
    isModelsLoading = false,
    onGenerate,
  }: {
    selectedModel: string;
    fewshot: number;
    grammarPrompting: boolean;
    grammarConstrainedDecoding: boolean;
    agentic: boolean;
    maxIterations: number;
    isGenerating?: boolean;
    models?: ModelOption[];
    isModelsLoading?: boolean;
    onGenerate: () => void | Promise<void>;
  } = $props();

  // The radio group only tracks the root macro-mode now
  let executionMode = $derived(agentic ? "agentic" : "direct");

  /**
   * Updates the agentic flag based on the selected execution mode.
   * @param value - The mode identifier ("agentic" or "direct").
   */
  function handleModeChange(value: string) {
    if (value === "agentic") {
      agentic = true;
    } else if (value === "direct") {
      agentic = false;
    }
  }
</script>

<CollapsibleCard
  title="Generation Settings"
  description="Configure the AI model and generation parameters."
>
  <div class="grid gap-6">
    <div class="grid gap-4">
      <div class="grid gap-2">
        <Label for="model-select">Model</Label>
        <ModelSelect
          {models}
          {selectedModel}
          {isModelsLoading}
          bind:selectedModel
        />
      </div>

      <div class="grid gap-4 sm:grid-cols-2">
        <div class="grid gap-2">
          <Label for="fewshot-slider">Few-shot examples: {fewshot}</Label>
          <Slider
            id="fewshot-slider"
            bind:value={fewshot}
            min={0}
            max={10}
            step={1}
          />
        </div>

        <div class="grid gap-2">
          <Label for="iterations-slider">Max iterations: {maxIterations}</Label>
          <Slider
            id="iterations-slider"
            bind:value={maxIterations}
            min={1}
            max={10}
            step={1}
          />
        </div>
      </div>
    </div>

    <div class="grid gap-4">
      <div class="flex items-center justify-between gap-4">
        <div class="grid gap-1">
          <Label>Grammar Prompting</Label>
          <p class="text-xs text-muted-foreground">
            Guide the model using structured grammar instructions.
          </p>
        </div>
        <Switch bind:checked={grammarPrompting} />
      </div>

      <div class="flex items-center justify-between gap-4">
        <div class="grid gap-1">
          <Label>Constrained Decoding</Label>
          <p class="text-xs text-muted-foreground">
            Enforce strict grammar at the token level.
          </p>
        </div>
        <Switch bind:checked={grammarConstrainedDecoding} />
      </div>

      <div class="grid gap-3">
        <Label>Execution Mode</Label>
        <RadioGroup
          value={executionMode}
          onValueChange={handleModeChange}
        >
          <div class="grid grid-cols-2 gap-4">
            <div class="flex items-center gap-2">
              <RadioGroup.Item value="agentic" id="mode-agentic" />
              <Label for="mode-agentic">Agentic Loop</Label>
            </div>
            <div class="flex items-center gap-2">
              <RadioGroup.Item value="direct" id="mode-direct" />
              <Label for="mode-direct">Direct Generation</Label>
            </div>
          </div>
        </RadioGroup>
      </div>
    </div>

    <div class="flex justify-end">
      <Button
        onclick={onGenerate}
        disabled={isGenerating}
        class="gap-2"
      >
        {#if isGenerating}
          <span class="animate-spin">⏳</span>
        {:else}
          <Send class="size-4" />
        {/if}
        Generate Diagram
      </Button>
    </div>
  </div>
</CollapsibleCard>
