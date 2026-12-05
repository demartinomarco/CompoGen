<script lang="ts">
  import { onMount, tick } from "svelte";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Select from "$lib/components/ui/select/index.js";
  import ConfigPanel from "$lib/components/config/ConfigPanel.svelte";
  import EvaluationConfigForm from "$lib/components/config/EvaluationConfigForm.svelte";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import MetricReport from "$lib/components/evaluation/MetricReport.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import DemoPicker from "$lib/components/items/DemoPicker.svelte";
  import SourceItemBadge from "$lib/components/items/SourceItemBadge.svelte";
  import { evaluateState } from "$lib/stores/evaluate.svelte";
  import { takeEvaluateHandoff } from "$lib/stores/handoff";
  import { toast } from "svelte-sonner";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import PlayIcon from "@lucide/svelte/icons/play";
  import PlusIcon from "@lucide/svelte/icons/plus";
  import XIcon from "@lucide/svelte/icons/x";
  import SaveIcon from "@lucide/svelte/icons/save";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";

  let { data } = $props();

  onMount(() => {
    const handoff = takeEvaluateHandoff();
    if (!handoff) return;
    // Auto-run once the handoff — and its reference diagram — is settled (E1);
    // a direct visit to /evaluate stays manual. The flag guards against
    // running after the view unmounted mid-fetch.
    let cancelled = false;
    void (async () => {
      await evaluateState.applyHandoff(handoff);
      if (cancelled) return;
      await tick();
      if (cancelled || !evaluateState.candidate.trim()) {
        toast.info("Loaded the generated diagram");
        return;
      }
      toast.info("Evaluating…");
      evaluateState.runEvaluation();
    })();
    return () => (cancelled = true);
  });

  const request = $derived(evaluateState.request());
  const stale = $derived(
    Boolean(evaluateState.report) &&
      JSON.stringify(request) !== evaluateState.evaluatedKey,
  );
  const isDefaultConfig = $derived(evaluateState.isDefaultConfig());

  // Persist the non-streaming state to sessionStorage (tab-close clears it).
  $effect(() => {
    evaluateState.snapshot();
  });
</script>

<svelte:head><title>Evaluate · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <div
      class="flex flex-wrap items-center gap-2 border-b px-3 py-2 md:px-5 lg:h-12 lg:py-0"
    >
      <h1 class="mr-2 text-base font-semibold">Evaluate</h1>
      <DemoPicker
        datasets={data.datasets}
        onpick={(item) => evaluateState.pickDemo(item)}
        label="Random item"
      />
      {#if evaluateState.generationId}
        <Badge variant="secondary" class="max-w-48 truncate">
          linked to {evaluateState.generationName ?? "saved generation"}
        </Badge>
      {/if}
      <div class="ml-auto flex items-center gap-2">
        <Button
          size="sm"
          class="gap-1.5"
          disabled={!evaluateState.candidate.trim() || evaluateState.running}
          onclick={() => evaluateState.runEvaluation()}
        >
          {#if evaluateState.running}<LoaderIcon
              class="size-4 animate-spin"
            />{:else}<PlayIcon class="size-4" />{/if}
          Evaluate
        </Button>
        <Button
          size="icon"
          variant={evaluateState.panelOpen ? "secondary" : "ghost"}
          class="size-8"
          aria-label="Toggle configuration panel"
          aria-pressed={evaluateState.panelOpen}
          onclick={() => (evaluateState.panelOpen = !evaluateState.panelOpen)}
        >
          <SlidersIcon class="size-4" />
        </Button>
      </div>
    </div>

    {#if data.catalogErrors.length}
      <Alert.Root variant="destructive" class="m-3 w-auto">
        <Alert.Title>Backend not available</Alert.Title>
        <Alert.Description>{data.catalogErrors.join(" ")}</Alert.Description>
      </Alert.Root>
    {/if}

    <div
      class="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_minmax(0,1fr)]"
    >
      <!-- 1. Specification -->
      <section
        class="flex min-h-[35dvh] flex-col border-b xl:border-r xl:border-b-0"
        aria-label="Specification"
      >
        <div class="flex flex-wrap items-center gap-2 px-3 pt-3 md:px-4">
          <Label for="eval-spec" class="text-sm font-medium"
            >Specification</Label
          >
          {#if evaluateState.sourceItem}
            <SourceItemBadge
              itemId={evaluateState.sourceItem.item_id}
              title={evaluateState.sourceItem.title}
              onclear={() => (evaluateState.sourceItem = null)}
            />
          {/if}
        </div>
        <div class="flex min-h-0 flex-1 flex-col p-3 md:px-4">
          <Textarea
            id="eval-spec"
            bind:value={evaluateState.specification}
            placeholder="Specification (needed by the intrinsic semantic metrics)."
            class="min-h-48 flex-1 resize-none text-sm leading-relaxed"
          />
        </div>
      </section>

      <!-- 2. Diagram(s): splits horizontally into generated / reference -->
      <section
        class="flex min-h-[70dvh] min-w-0 flex-col border-b xl:min-h-0 xl:border-r xl:border-b-0"
        aria-label="Diagrams"
      >
        <div class="flex min-h-0 flex-1 flex-col gap-3 p-3 md:px-4">
          <div
            class="flex min-h-72 flex-1 flex-col overflow-hidden rounded-lg border"
          >
            <DiagramViewer
              bind:source={evaluateState.candidate}
              editable
              bind:view={evaluateState.candidateView}
              title={evaluateState.showReference ? "Generated" : "Diagram"}
            >
              {#snippet actions()}
                {#if !evaluateState.showReference}
                  <Button
                    size="sm"
                    variant="ghost"
                    class="h-8 gap-1"
                    onclick={() => (evaluateState.showReference = true)}
                  >
                    <PlusIcon class="size-4" /> Reference
                  </Button>
                {/if}
              {/snippet}
            </DiagramViewer>
          </div>
          {#if evaluateState.showReference}
            <div
              class="flex min-h-72 flex-1 flex-col overflow-hidden rounded-lg border"
            >
              <DiagramViewer
                bind:source={evaluateState.reference}
                editable
                bind:view={evaluateState.referenceView}
                title="Reference"
                placeholder="Paste a reference diagram (PlantUML), or pick an expert diagram of the source item."
              >
                {#snippet actions()}
                  {#if evaluateState.sourceItem && evaluateState.sourceItem.diagrams.length}
                    <Select.Root
                      type="single"
                      value={evaluateState.referenceOrigin?.diagramId ?? ""}
                      onValueChange={(v) =>
                        evaluateState.sourceItem &&
                        evaluateState.setReferenceFromItem(
                          evaluateState.sourceItem,
                          v,
                        )}
                    >
                      <Select.Trigger
                        size="sm"
                        class="h-8 w-28"
                        aria-label="Expert diagram of the source item"
                      >
                        {evaluateState.referenceOrigin &&
                        evaluateState.referenceOrigin.content.trim() ===
                          evaluateState.reference.trim()
                          ? evaluateState.referenceOrigin.diagramId
                          : "custom"}
                      </Select.Trigger>
                      <Select.Content>
                        {#each evaluateState.sourceItem.diagrams as d (d.diagram_id)}
                          <Select.Item value={d.diagram_id} label={d.diagram_id}
                            >{d.diagram_id}</Select.Item
                          >
                        {/each}
                      </Select.Content>
                    </Select.Root>
                  {/if}
                  <Button
                    size="icon"
                    variant="ghost"
                    class="size-8"
                    aria-label="Remove the reference"
                    onclick={() => evaluateState.removeReference()}
                  >
                    <XIcon class="size-4" />
                  </Button>
                {/snippet}
              </DiagramViewer>
            </div>
          {/if}
        </div>
      </section>

      <!-- 3. Report -->
      <section class="flex min-h-[40dvh] min-w-0 flex-col" aria-label="Report">
        <div class="flex flex-wrap items-center gap-2 px-3 pt-3 md:px-4">
          <span class="text-sm font-medium">Report</span>
          {#if stale}<Badge variant="outline">inputs changed</Badge>{/if}
          <div class="ml-auto flex gap-2">
            <FeedbackButton
              session={data.session}
              targetType="evaluation"
              targetId={evaluateState.savedEvaluationId}
              snapshot={evaluateState.report as Record<string, unknown> | null}
              disabled={!evaluateState.report || evaluateState.running}
            />
            <Button
              size="sm"
              variant="outline"
              class="gap-1.5"
              disabled={!evaluateState.report ||
                evaluateState.running ||
                evaluateState.saving ||
                Boolean(evaluateState.savedEvaluationId)}
              onclick={() => evaluateState.saveEvaluation(data.session)}
            >
              <SaveIcon class="size-4" />
              {evaluateState.savedEvaluationId ? "Saved" : "Save"}
            </Button>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto p-3 md:px-4">
          {#if evaluateState.error}
            <Alert.Root variant="destructive" class="mb-3">
              <Alert.Title>Evaluation failed</Alert.Title>
              <Alert.Description>{evaluateState.error}</Alert.Description>
            </Alert.Root>
          {/if}
          {#if evaluateState.running}
            <div class="grid gap-3">
              <Skeleton class="h-24" /><Skeleton class="h-24" /><Skeleton
                class="h-40"
              />
            </div>
          {:else if evaluateState.report}
            <MetricReport
              report={evaluateState.report}
              metrics={data.metrics}
            />
          {:else}
            <p class="text-sm text-muted-foreground">
              Paste or open a diagram and press Evaluate. Add a reference
              diagram to enable the extrinsic metrics (CodeBLEU, reference
              embedding, LLM judge with reference, graph similarity).
            </p>
          {/if}
        </div>
      </section>
    </div>
  </div>

  <ConfigPanel bind:open={evaluateState.panelOpen} title="Evaluation settings">
    <EvaluationConfigForm
      bind:config={evaluateState.config}
      caps={data.capabilities}
      metrics={data.metrics}
      hasReference={evaluateState.hasReference()}
      hasSpecification={evaluateState.specification.trim().length > 0}
    />
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultConfig}
        onclick={() => evaluateState.restoreDefaults()}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>
