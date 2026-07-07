<script lang="ts">
  import Send from "@tabler/icons-svelte/icons/send";

  import { Button } from "$lib/components/ui/button/index.js";
  import * as Card from "$lib/components/ui/card/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Slider } from "$lib/components/ui/slider";
  import { Switch } from "$lib/components/ui/switch";
  import { Input } from "$lib/components/ui/input";

  import type { ModelOption } from "../types";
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

  function setAgenticMode(checked: boolean) {
    agentic = checked;

    if (checked) {
      grammarConstrainedDecoding = false;
    }
  }

  function setGrammarConstrainedDecoding(checked: boolean) {
    grammarConstrainedDecoding = checked;

    if (checked) {
      agentic = false;
    }
  }
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Settings</Card.Title>
    <Card.Description>Choose the settings to use for the generation.</Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-6">
    <ModelSelect
      bind:value={selectedModel}
      {models}
      isLoading={isModelsLoading}
    />

    <div class="grid gap-3">
      <div class="flex items-center justify-between">
        <Label for="fewshot">Few-shot examples</Label>
        <span class="text-sm text-muted-foreground">{fewshot}</span>
      </div>

      <Slider id="fewshot" type="single" bind:value={fewshot} min={0} max={3} step={1} />
    </div>

    <div class="flex justify-between">
      <Label for="gp">Grammar prompting</Label>
      <Switch id="gp" bind:checked={grammarPrompting} />
    </div>

    <div class="flex justify-between">
      <Label for="gcd">Grammar constrained decoding</Label>
      <Switch
        id="gcd"
        checked={grammarConstrainedDecoding}
        onCheckedChange={setGrammarConstrainedDecoding}
      />
    </div>

    <div class="flex justify-between">
      <Label for="agentic">Agentic</Label>
      <Switch id="agentic" checked={agentic} onCheckedChange={setAgenticMode} />
    </div>

    <div class="grid gap-3">
      <div class="flex items-center justify-between">
        <Label for="max-iterations">Max iterations</Label>
        <Input
          id="max-iterations"
          type="number"
          disabled={!agentic}
          bind:value={maxIterations}
          min="1"
          max="50"
          class="w-16 rounded border bg-background px-2 py-1 text-right text-sm"
        />
      </div>
    </div>
  </Card.Content>

  <Card.Footer>
    <Button
      class="w-full p-6"
      onclick={onGenerate}
      disabled={isGenerating || isModelsLoading || models.length === 0}
    >
      <Send class="mr-2 size-4" />
      {isGenerating ? "Generating…" : "Generate"}
    </Button>
  </Card.Footer>
</Card.Root>
