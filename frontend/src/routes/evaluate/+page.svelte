<script lang="ts">
  import { onMount } from "svelte";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Select from "$lib/components/ui/select/index.js";
  import ConfigPanel from "$lib/components/config/ConfigPanel.svelte";
  import { deepEqual } from "$lib/utils";
  import EvaluationConfigForm, {
    defaultEvaluationConfig,
    type EvaluationConfig,
  } from "$lib/components/config/EvaluationConfigForm.svelte";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import MetricReport from "$lib/components/evaluation/MetricReport.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import DemoPicker from "$lib/components/items/DemoPicker.svelte";
  import SourceItemBadge from "$lib/components/items/SourceItemBadge.svelte";
  import { api, unwrap, getItem } from "$lib/api/client";
  import { takeEvaluateHandoff } from "$lib/stores/handoff";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";
  import type {
    EvaluationReport,
    EvaluationRequest,
    ItemDetail,
  } from "$lib/api/schema";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import PlayIcon from "@lucide/svelte/icons/play";
  import PlusIcon from "@lucide/svelte/icons/plus";
  import XIcon from "@lucide/svelte/icons/x";
  import SaveIcon from "@lucide/svelte/icons/save";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import { toast } from "svelte-sonner";

  let { data } = $props();

  let specification = $state("");
  let candidate = $state("");
  let sourceItem = $state<ItemDetail | null>(null);
  let generationId = $state<string | null>(null);
  let generationName = $state<string | null>(null);

  /** Reference: a dataset diagram (sent by id while unchanged) or pasted text. */
  let showReference = $state(false);
  let reference = $state("");
  let referenceOrigin = $state<{
    itemId: string;
    diagramId: string;
    content: string;
  } | null>(null);

  let config = $state<EvaluationConfig>(defaultEvaluationConfig());
  let panelOpen = $state(false);
  const isDefaultConfig = $derived(
    deepEqual(config, defaultEvaluationConfig()),
  );

  function restoreDefaults() {
    config = defaultEvaluationConfig();
  }
  let report = $state<EvaluationReport | null>(null);
  let evaluatedKey = $state("");
  let running = $state(false);
  let error = $state("");
  let savedEvaluationId = $state<string | null>(null);
  let saving = $state(false);

  const hasReference = $derived(showReference && reference.trim().length > 0);
  const request = $derived<EvaluationRequest>({
    candidate: candidate.trim(),
    specification: specification.trim() || null,
    source_item_id: sourceItem?.item_id ?? null,
    reference: hasReference
      ? referenceOrigin && referenceOrigin.content.trim() === reference.trim()
        ? {
            item_id: referenceOrigin.itemId,
            diagram_id: referenceOrigin.diagramId,
          }
        : { text: reference }
      : null,
    metrics: config.metrics,
    judge_model: config.judge_model,
    embedding_model: config.embedding_model,
    heuristics: config.heuristics,
  });
  const stale = $derived(
    Boolean(report) && JSON.stringify(request) !== evaluatedKey,
  );

  onMount(() => {
    const handoff = takeEvaluateHandoff();
    if (handoff) {
      specification = handoff.specification;
      candidate = handoff.candidate;
      generationId = handoff.generationId;
      generationName = handoff.generationName ?? null;
      if (handoff.sourceItemId) {
        getItem(handoff.sourceItemId)
          .then((item) => {
            sourceItem = item;
            // Offer the expert diagram(s) of the source item as reference.
            if (item.diagrams.length)
              setReferenceFromItem(item, item.diagrams[0].diagram_id);
          })
          .catch(() => (sourceItem = null));
      }
      toast.info("Loaded the generated diagram");
    }
  });

  function setReferenceFromItem(item: ItemDetail, diagramId: string) {
    const diagram = item.diagrams.find((d) => d.diagram_id === diagramId);
    if (!diagram) return;
    reference = diagram.content;
    referenceOrigin = {
      itemId: item.item_id,
      diagramId,
      content: diagram.content,
    };
    showReference = true;
  }

  /** Demo: SE II items have two expert architectures → v0 as "generated", v1 as reference. */
  function pickDemo(item: ItemDetail) {
    sourceItem = item;
    specification = item.specification;
    generationId = null;
    generationName = null;
    candidate = item.diagrams[0]?.content ?? "";
    if (item.diagrams.length > 1) {
      setReferenceFromItem(item, item.diagrams[1].diagram_id);
    } else {
      showReference = false;
      reference = "";
      referenceOrigin = null;
    }
    report = null;
    toast.info(
      item.diagrams.length > 1
        ? `${item.title}: architecture v0 vs v1 (reference)`
        : `${item.title}: one architecture (no reference)`,
    );
  }

  function removeReference() {
    showReference = false;
    reference = "";
    referenceOrigin = null;
  }

  async function runEvaluation() {
    if (!candidate.trim()) return;
    running = true;
    error = "";
    savedEvaluationId = null;
    const body = $state.snapshot(request) as EvaluationRequest;
    try {
      report = unwrap(await api.POST("/v1/evaluate", { body }));
      evaluatedKey = JSON.stringify(body);
    } catch (e) {
      error = (e as Error).message;
    } finally {
      running = false;
    }
  }

  async function saveEvaluation() {
    if (!report) return;
    if (!data.session.user) {
      authDialog.show("login", "Log in to save evaluations.");
      return;
    }
    if (!data.session.can_save) {
      toast.info(
        "Your account is waiting for authorization by an administrator.",
      );
      return;
    }
    saving = true;
    try {
      const saved = unwrap(
        await api.POST("/v1/evaluations", {
          body: {
            report: $state.snapshot(report) as EvaluationReport,
            generation_id: generationId,
          },
        }),
      );
      savedEvaluationId = saved.id;
      toast.success(
        generationName
          ? `Evaluation saved with “${generationName}”`
          : "Evaluation saved",
      );
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      saving = false;
    }
  }
</script>

<svelte:head><title>Evaluate · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <div class="flex flex-wrap items-center gap-2 border-b px-3 py-2 md:px-5">
      <h1 class="mr-2 text-base font-semibold">Evaluate</h1>
      <DemoPicker
        datasets={data.datasets}
        onpick={pickDemo}
        label="Random item"
      />
      {#if generationId}
        <Badge variant="secondary" class="max-w-48 truncate">
          linked to {generationName ?? "saved generation"}
        </Badge>
      {/if}
      <div class="ml-auto flex items-center gap-2">
        <Button
          size="sm"
          class="gap-1.5"
          disabled={!candidate.trim() || running}
          onclick={runEvaluation}
        >
          {#if running}<LoaderIcon
              class="size-4 animate-spin"
            />{:else}<PlayIcon class="size-4" />{/if}
          Evaluate
        </Button>
        <Button
          size="icon"
          variant={panelOpen ? "secondary" : "ghost"}
          class="size-8"
          aria-label="Toggle configuration panel"
          aria-pressed={panelOpen}
          onclick={() => (panelOpen = !panelOpen)}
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
          {#if sourceItem}
            <SourceItemBadge
              itemId={sourceItem.item_id}
              title={sourceItem.title}
              onclear={() => (sourceItem = null)}
            />
          {/if}
        </div>
        <div class="flex min-h-0 flex-1 flex-col p-3 md:px-4">
          <Textarea
            id="eval-spec"
            bind:value={specification}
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
              bind:source={candidate}
              editable
              view="code"
              title={showReference ? "Generated" : "Diagram"}
            >
              {#snippet actions()}
                {#if !showReference}
                  <Button
                    size="sm"
                    variant="ghost"
                    class="h-8 gap-1"
                    onclick={() => (showReference = true)}
                  >
                    <PlusIcon class="size-4" /> Reference
                  </Button>
                {/if}
              {/snippet}
            </DiagramViewer>
          </div>
          {#if showReference}
            <div
              class="flex min-h-72 flex-1 flex-col overflow-hidden rounded-lg border"
            >
              <DiagramViewer
                bind:source={reference}
                editable
                view="code"
                title="Reference"
                placeholder="Paste a reference diagram (PlantUML), or pick an expert diagram of the source item."
              >
                {#snippet actions()}
                  {#if sourceItem && sourceItem.diagrams.length}
                    <Select.Root
                      type="single"
                      value={referenceOrigin?.diagramId ?? ""}
                      onValueChange={(v) =>
                        sourceItem && setReferenceFromItem(sourceItem, v)}
                    >
                      <Select.Trigger
                        size="sm"
                        class="h-8 w-28"
                        aria-label="Expert diagram of the source item"
                      >
                        {referenceOrigin &&
                        referenceOrigin.content.trim() === reference.trim()
                          ? referenceOrigin.diagramId
                          : "custom"}
                      </Select.Trigger>
                      <Select.Content>
                        {#each sourceItem.diagrams as d (d.diagram_id)}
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
                    onclick={removeReference}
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
              targetId={savedEvaluationId}
              snapshot={report as Record<string, unknown> | null}
              disabled={!report || running}
            />
            <Button
              size="sm"
              variant="outline"
              class="gap-1.5"
              disabled={!report ||
                running ||
                saving ||
                Boolean(savedEvaluationId)}
              onclick={saveEvaluation}
            >
              <SaveIcon class="size-4" />
              {savedEvaluationId ? "Saved" : "Save"}
            </Button>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto p-3 md:px-4">
          {#if error}
            <Alert.Root variant="destructive" class="mb-3">
              <Alert.Title>Evaluation failed</Alert.Title>
              <Alert.Description>{error}</Alert.Description>
            </Alert.Root>
          {/if}
          {#if running}
            <div class="grid gap-3">
              <Skeleton class="h-24" /><Skeleton class="h-24" /><Skeleton
                class="h-40"
              />
            </div>
          {:else if report}
            <MetricReport {report} metrics={data.metrics} />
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

  <ConfigPanel bind:open={panelOpen} title="Evaluation settings">
    <EvaluationConfigForm
      bind:config
      caps={data.capabilities}
      metrics={data.metrics}
      {hasReference}
      hasSpecification={specification.trim().length > 0}
    />
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultConfig}
        onclick={restoreDefaults}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>
