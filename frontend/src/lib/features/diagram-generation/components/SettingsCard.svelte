<script lang="ts">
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

  function handleModeChange(value: string) {
    if (value === "agentic") {
      agentic = true;
    } else if (value === "direct") {
      agentic = false;
    }
  }
</script>

<CollapsibleCard
  value="settings"
  title="Settings"
  description="Configure generation parameters."
  defaultOpen
>
  <div class="space-y-6">
    <!-- Model Selection -->
    <div>
      <ModelSelect
        bind:value={selectedModel}
        {models}
        isLoading={isModelsLoading}
      />
    </div>

    <!-- General Settings -->
    <div class="space-y-4">
      <div class="flex items-center justify-between">
        <Tooltip.Provider>
          <Tooltip.Root>
            <Tooltip.Trigger
              class="text-sm font-medium hover:underline decoration-dashed underline-offset-4"
            >
              Few-shot examples
            </Tooltip.Trigger>
            <Tooltip.Content
              >Number of example prompt-diagram pairs to include.</Tooltip.Content
            >
          </Tooltip.Root>
        </Tooltip.Provider>
        <span class="text-xs font-mono">{fewshot}</span>
      </div>
      <Slider type="single" bind:value={fewshot} min={0} max={3} step={1} />

      <div class="flex items-center justify-between">
        <Tooltip.Provider>
          <Tooltip.Root>
            <Tooltip.Trigger
              class="text-sm font-medium hover:underline decoration-dashed underline-offset-4"
            >
              Grammar prompting
            </Tooltip.Trigger>
            <Tooltip.Content
              >Injects PlantUML grammar into the system prompt.</Tooltip.Content
            >
          </Tooltip.Root>
        </Tooltip.Provider>
        <Switch bind:checked={grammarPrompting} />
      </div>
    </div>

    <!-- Generation Pipeline -->
    <div class="space-y-3 pt-2">
      <Label class="text-sm font-semibold">Generation Pipeline</Label>

      <RadioGroup.Root
        value={executionMode}
        onValueChange={handleModeChange}
        class="space-y-3"
      >
        <!-- Direct Inference Option Group -->
        <div class="flex flex-col gap-3">
          <div class="flex items-center gap-3">
            <RadioGroup.Item value="direct" id="mode-direct" />
            <Tooltip.Provider>
              <Tooltip.Root>
                <Tooltip.Trigger>
                  <label
                    for="mode-direct"
                    class="text-sm font-normal cursor-pointer hover:underline decoration-dashed underline-offset-4"
                  >
                    Direct Inference
                  </label>
                </Tooltip.Trigger>
                <Tooltip.Content
                  >Standard quick stream prompt evaluation without logic routing
                  or continuous execution loops.</Tooltip.Content
                >
              </Tooltip.Root>
            </Tooltip.Provider>
          </div>

          <!-- Indented Grammar Sub-block -->
          <!-- Becomes interactive only when 'direct' inference mode is active -->
          <div
            class="pl-7 space-y-3 transition-opacity duration-200 {executionMode ===
            'direct'
              ? 'opacity-100'
              : 'opacity-30 pointer-events-none'}"
          >
            <div class="flex items-center justify-between gap-4">
              <Tooltip.Provider>
                <Tooltip.Root>
                  <Tooltip.Trigger>
                    <label
                      for="gcd-switch"
                      class="text-sm cursor-pointer hover:underline decoration-dashed underline-offset-4 transition-colors {executionMode ===
                      'direct'
                        ? 'text-foreground'
                        : 'text-muted-foreground'}"
                    >
                      Grammar constrained decoding
                    </label>
                  </Tooltip.Trigger>
                  <Tooltip.Content class="max-w-xs"
                    >Enforces output structure using GBNF rules at the token
                    layer.</Tooltip.Content
                  >
                </Tooltip.Root>
              </Tooltip.Provider>

              <Switch
                id="gcd-switch"
                disabled={executionMode !== "direct"}
                bind:checked={grammarConstrainedDecoding}
              />
            </div>
          </div>
        </div>

        <!-- Agentic Workflow Options Stack -->
        <div class="flex flex-col gap-3">
          <div class="flex items-center gap-3">
            <RadioGroup.Item value="agentic" id="mode-agentic" />
            <Tooltip.Provider>
              <Tooltip.Root>
                <Tooltip.Trigger>
                  <label
                    for="mode-agentic"
                    class="text-sm font-normal cursor-pointer hover:underline decoration-dashed underline-offset-4"
                  >
                    Agentic Workflow
                  </label>
                </Tooltip.Trigger>
                <Tooltip.Content
                  >Enables autonomous reasoning loops and tool usage.</Tooltip.Content
                >
              </Tooltip.Root>
            </Tooltip.Provider>
          </div>

          <!-- Indented Sub-settings Block -->
          <div
            class="pl-7 space-y-3 transition-opacity duration-200 {agentic
              ? 'opacity-100'
              : 'opacity-30 pointer-events-none'}"
          >
            <div class="flex items-center justify-between gap-4">
              <Tooltip.Provider>
                <Tooltip.Root>
                  <Tooltip.Trigger>
                    <label
                      for="max-iterations"
                      class="text-sm cursor-pointer hover:underline decoration-dashed underline-offset-4 transition-colors {agentic
                        ? 'text-foreground'
                        : 'text-muted-foreground'}"
                    >
                      Max iterations
                    </label>
                  </Tooltip.Trigger>
                  <Tooltip.Content
                    >Caps numbers of tool calls to prevent infinite runs or
                    excessive token spend.</Tooltip.Content
                  >
                </Tooltip.Root>
              </Tooltip.Provider>

              <Input
                id="max-iterations"
                type="number"
                disabled={!agentic}
                bind:value={maxIterations}
                min="1"
                max="50"
                class="w-16 h-8 text-right text-sm"
              />
            </div>
          </div>
        </div>
      </RadioGroup.Root>
    </div>
  </div>

  {#snippet footer()}
    <Button
      class="w-full p-6"
      onclick={onGenerate}
      disabled={isGenerating || isModelsLoading || models.length === 0}
    >
      <Send class="mr-2 size-4" />
      {isGenerating ? "Generating…" : "Generate"}
    </Button>
  {/snippet}
</CollapsibleCard>
