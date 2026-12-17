<script lang="ts" module>
  import type { MetricId } from "$lib/api/schema";

  export type EvaluationConfig = {
    /** null = default suite */
    metrics: MetricId[] | null;
    judge_model: string | null;
    embedding_model: string | null;
    heuristics: "default" | "all";
  };

  export const defaultEvaluationConfig = (): EvaluationConfig => ({
    metrics: null,
    judge_model: null,
    embedding_model: null,
    heuristics: "default",
  });
</script>

<script lang="ts">
  import * as Select from "$lib/components/ui/select/index.js";
  import { Checkbox } from "$lib/components/ui/checkbox/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import { Separator } from "$lib/components/ui/separator/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import { modelDisplayName } from "$lib/config/constraints";
  import type { CapabilitiesResponse, MetricsCatalog } from "$lib/api/schema";

  let {
    config = $bindable(),
    caps,
    metrics,
    hasReference,
    hasSpecification,
  }: {
    config: EvaluationConfig;
    caps: CapabilitiesResponse | null;
    metrics: MetricsCatalog | null;
    hasReference: boolean;
    hasSpecification: boolean;
  } = $props();

  const judges = $derived(
    (caps?.models ?? []).filter((m) => !m.embedding && m.available),
  );
  const embedders = $derived((caps?.models ?? []).filter((m) => m.embedding));
  const defaultSuite = $derived(
    (metrics?.metrics ?? []).filter((m) => m.in_default_suite).map((m) => m.id),
  );
  const selected = $derived(config.metrics ?? defaultSuite);
  const defaultJudge = $derived(
    metrics?.judge_model ?? caps?.defaults?.judge?.model ?? null,
  );
  const defaultEmbedding = $derived(
    metrics?.embedding_model ?? caps?.defaults?.embedding?.model ?? null,
  );

  function disabledReason(
    m: NonNullable<MetricsCatalog>["metrics"][number],
  ): string | null {
    if (m.needs_reference && !hasReference)
      return "Needs a reference diagram (add one in the diagram column).";
    if (!hasSpecification && (m.id === "embedding_spec" || m.needs_judge))
      return "Needs the specification.";
    return null;
  }

  function toggle(id: MetricId, on: boolean) {
    const next = on
      ? [...new Set([...selected, id])]
      : selected.filter((x) => x !== id);
    const same =
      next.length === defaultSuite.length &&
      next.every((x) => defaultSuite.includes(x));
    config = { ...config, metrics: same ? null : next };
  }

  const families = [
    { id: "syntactic", label: "Syntactic" },
    { id: "semantic", label: "Semantic" },
    { id: "structural", label: "Structural" },
  ] as const;
</script>

<div class="grid gap-4 text-sm">
  <section class="grid gap-2">
    <h3
      class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
    >
      Metrics
    </h3>
    {#each families as family (family.id)}
      <div class="grid gap-1">
        <span class="text-xs font-medium">{family.label}</span>
        {#each (metrics?.metrics ?? []).filter((m) => m.family === family.id) as m (m.id)}
          {@const reason = disabledReason(m)}
          <div class="flex items-center gap-2">
            <Checkbox
              id="eval-metric-{m.id}"
              checked={selected.includes(m.id) && !reason}
              disabled={Boolean(reason)}
              onCheckedChange={(c) => toggle(m.id, c === true)}
            />
            <Tooltip.Root>
              <Tooltip.Trigger>
                {#snippet child({ props })}
                  <Label
                    {...props}
                    for="eval-metric-{m.id}"
                    class="text-xs font-normal {reason
                      ? 'text-muted-foreground'
                      : ''}"
                  >
                    {m.number}. {m.name}
                    <span class="text-muted-foreground">({m.mode})</span>
                  </Label>
                {/snippet}
              </Tooltip.Trigger>
              <Tooltip.Content class="max-w-72"
                >{reason ?? m.description}</Tooltip.Content
              >
            </Tooltip.Root>
            {#if m.provisional}
              <Badge variant="outline" class="text-[10px]">provisional</Badge>
            {/if}
          </div>
        {/each}
      </div>
    {/each}
    <p class="text-xs text-muted-foreground">
      {config.metrics
        ? "Custom selection."
        : "Default suite (as in the paper)."}
    </p>
  </section>

  <Separator />
  <section class="grid gap-3">
    <div class="grid gap-1.5">
      <Label for="eval-judge" class="text-xs">LLM judge</Label>
      <Select.Root
        type="single"
        value={config.judge_model ?? "__default"}
        onValueChange={(v) =>
          (config = { ...config, judge_model: v === "__default" ? null : v })}
      >
        <Select.Trigger id="eval-judge" class="w-full" size="sm">
          <span class="truncate"
            >{config.judge_model ??
              `Default (${defaultJudge ?? "server"})`}</span
          >
        </Select.Trigger>
        <Select.Content>
          <Select.Item value="__default" label="Default"
            >Default ({defaultJudge ?? "server"})</Select.Item
          >
          {#each judges as m (m.model_host + m.model)}
            <Select.Item value={m.model} label={modelDisplayName(m)}>
              <span class="min-w-0 truncate" title={m.name}>
                {modelDisplayName(m)}
              </span>
            </Select.Item>
          {/each}
        </Select.Content>
      </Select.Root>
    </div>
    <div class="grid gap-1.5">
      <Label for="eval-embedding" class="text-xs">Embedding model</Label>
      <Select.Root
        type="single"
        value={config.embedding_model ?? "__default"}
        onValueChange={(v) =>
          (config = {
            ...config,
            embedding_model: v === "__default" ? null : v,
          })}
      >
        <Select.Trigger id="eval-embedding" class="w-full" size="sm">
          <span class="truncate">
            {config.embedding_model ??
              `Default (${defaultEmbedding ?? "server"})`}
          </span>
        </Select.Trigger>
        <Select.Content>
          <Select.Item value="__default" label="Default">
            Default ({defaultEmbedding ?? "server"})
          </Select.Item>
          {#each embedders as m (m.model_host + m.model)}
            <Select.Item value={m.model} label={modelDisplayName(m)}>
              <span class="min-w-0 truncate" title={m.name}>
                {modelDisplayName(m)}
              </span>
            </Select.Item>
          {/each}
        </Select.Content>
      </Select.Root>
    </div>
    <div class="grid gap-1.5">
      <Label for="eval-heuristics" class="text-xs">Heuristics</Label>
      <Select.Root
        type="single"
        value={config.heuristics}
        onValueChange={(v) =>
          (config = { ...config, heuristics: v as "default" | "all" })}
      >
        <Select.Trigger id="eval-heuristics" class="w-full" size="sm">
          {config.heuristics === "default"
            ? `Default (${metrics?.default_heuristics.length ?? 11})`
            : "All (~70)"}
        </Select.Trigger>
        <Select.Content>
          <Select.Item value="default" label="Default"
            >Default (paper)</Select.Item
          >
          <Select.Item value="all" label="All">All</Select.Item>
        </Select.Content>
      </Select.Root>
    </div>
    <p class="text-xs text-muted-foreground">
      Provisional metrics use a model without calibration: the report shows raw
      scores, decisions are indicative.
    </p>
  </section>
</div>
