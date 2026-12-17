<script lang="ts">
  import { Badge } from "$lib/components/ui/badge/index.js";
  import * as Table from "$lib/components/ui/table/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import type {
    EvaluationReport,
    MetricResult,
    MetricsCatalog,
  } from "$lib/api/schema";
  import CheckIcon from "@lucide/svelte/icons/check";
  import XIcon from "@lucide/svelte/icons/x";
  import MinusIcon from "@lucide/svelte/icons/minus";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import { staleNotice } from "$lib/evaluation/calibration";
  import { booleanOutcome, isBooleanMetric } from "$lib/evaluation/display";
  import { formatDateTime } from "$lib/datetime";

  let {
    report,
    metrics,
    pending = [],
    inputsChanged = false,
  }: {
    report: EvaluationReport;
    metrics: MetricsCatalog | null;
    /** E2: metrics still being computed, shown as placeholders in their group. */
    pending?: string[];
    /** F3: the inputs diverged from this report — dim the cards so stale
     * numbers cannot be read as current (the callout above explains why). */
    inputsChanged?: boolean;
  } = $props();

  /** Placeholder results for the pending metrics (family/mode from the catalog). */
  const placeholders = $derived(
    pending
      .filter((id) => id !== "heuristics")
      .map((id) => {
        const m = metrics?.metrics.find((x) => x.id === id);
        return {
          metric: id,
          family: m?.family ?? "syntactic",
          mode: m?.mode ?? "intrinsic",
          status: "pending",
        } as unknown as MetricResult;
      }),
  );

  const GROUPS = [
    { mode: "intrinsic", family: "syntactic", label: "Intrinsic · syntactic" },
    { mode: "intrinsic", family: "semantic", label: "Intrinsic · semantic" },
    { mode: "extrinsic", family: "syntactic", label: "Extrinsic · syntactic" },
    { mode: "extrinsic", family: "semantic", label: "Extrinsic · semantic" },
    {
      mode: "extrinsic",
      family: "structural",
      label: "Extrinsic · structural",
    },
  ] as const;

  const scalar = $derived([
    ...report.results.filter((r) => r.metric !== "heuristics"),
    ...placeholders,
  ]);
  const heuristicsPending = $derived(pending.includes("heuristics"));
  const heuristics = $derived(
    report.results.find((r) => r.metric === "heuristics"),
  );
  const groups = $derived(
    GROUPS.map((g) => ({
      ...g,
      results: scalar.filter((r) => r.mode === g.mode && r.family === g.family),
    })).filter((g) => g.results.length),
  );
  const others = $derived(
    scalar.filter(
      (r) => !GROUPS.some((g) => g.mode === r.mode && g.family === r.family),
    ),
  );

  function info(r: MetricResult) {
    return metrics?.metrics.find((m) => m.id === r.metric);
  }

  function fmt(value: number | null | undefined, digits = 3) {
    if (value == null) return "–";
    return Number.isInteger(value) ? String(value) : value.toFixed(digits);
  }

  function heuristicFlag(h: {
    value: number | null;
    expert_median?: number | null;
    direction?: string | null;
  }) {
    if (
      h.value == null ||
      h.expert_median == null ||
      h.direction === "neutral" ||
      !h.direction
    )
      return "";
    const better =
      h.direction === "higher_better"
        ? h.value >= h.expert_median
        : h.value <= h.expert_median;
    return better
      ? "text-green-700 dark:text-green-400"
      : "text-amber-700 dark:text-amber-400";
  }
</script>

{#snippet decision(r: MetricResult)}
  {@const stale = staleNotice(r)}
  {#if (r.status as string) === "pending"}
    <span
      class="inline-flex items-center gap-1 text-xs text-muted-foreground"
      data-testid="metric-pending"
    >
      <LoaderIcon class="size-3.5 animate-spin" /> computing…
    </span>
  {:else if r.status !== "ok"}
    <Badge variant="outline" class="text-[10px]">{r.status}</Badge>
  {:else if stale}
    <span
      class="inline-flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400"
      title={stale.note}
    >
      {#if r.decision === true}<CheckIcon class="size-4" /> yes ·
      {:else if r.decision === false}<XIcon class="size-4" /> no ·
      {/if}{stale.label}
    </span>
  {:else if r.decision === true}
    <span
      class="inline-flex items-center gap-1 text-green-700 dark:text-green-400"
    >
      <CheckIcon class="size-4" /> pass
    </span>
  {:else if r.decision === false}
    <span class="inline-flex items-center gap-1 text-red-700 dark:text-red-400">
      <XIcon class="size-4" /> fail
    </span>
  {:else}
    <MinusIcon class="size-4 text-muted-foreground" />
  {/if}
{/snippet}

<div class="grid gap-4 {inputsChanged ? 'opacity-60' : ''}">
  {#each [...groups, ...(others.length ? [{ label: "Other", results: others }] : [])] as group (group.label)}
    <section class="grid gap-2">
      <h3
        class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
      >
        {group.label}
      </h3>
      {#each group.results as r (r.metric)}
        {@const m = info(r)}
        <div class="rounded-lg border p-3">
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <div
                class="flex flex-wrap items-center gap-1.5 text-sm font-medium"
              >
                {m?.name ?? r.metric}
                {#if r.provisional}
                  <Tooltip.Root>
                    <Tooltip.Trigger>
                      {#snippet child({ props })}
                        <Badge {...props} variant="outline" class="text-[10px]"
                          >provisional</Badge
                        >
                      {/snippet}
                    </Tooltip.Trigger>
                    <Tooltip.Content class="max-w-64">
                      The model used is not calibrated yet: the threshold and π
                      are indicative.
                    </Tooltip.Content>
                  </Tooltip.Root>
                {:else if r.calibration_status === "stale"}
                  <Tooltip.Root>
                    <Tooltip.Trigger>
                      {#snippet child({ props })}
                        <Badge {...props} variant="outline" class="text-[10px]"
                          >stale calibration</Badge
                        >
                      {/snippet}
                    </Tooltip.Trigger>
                    <Tooltip.Content class="max-w-64">
                      {r.calibration_reason ?? "Recalibration needed"}: no
                      threshold or π; the verdict or score is uncalibrated.
                    </Tooltip.Content>
                  </Tooltip.Root>
                {/if}
              </div>
              {#if r.model}<div class="text-xs text-muted-foreground">
                  {r.model}
                </div>{/if}
            </div>
            <div class="shrink-0 text-sm">{@render decision(r)}</div>
          </div>
          {#if staleNotice(r)}
            <p
              class="mt-2 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-300"
            >
              {staleNotice(r)?.note}
            </p>
          {/if}
          {#if r.status === "ok" && isBooleanMetric(r.metric)}
            {@const outcome = booleanOutcome(r)}
            <!-- E3: boolean metrics (syntax, LLM judge) read as a tick or a cross;
                 no raw value or threshold to interpret. -->
            <div
              class="mt-2 flex items-center justify-between gap-2 text-xs"
              data-testid="boolean-metric"
            >
              <span
                class="inline-flex items-center gap-1.5 text-sm font-medium {outcome.value ===
                true
                  ? 'text-green-700 dark:text-green-400'
                  : outcome.value === false
                    ? 'text-red-700 dark:text-red-400'
                    : 'text-muted-foreground'}"
              >
                {#if outcome.value === true}
                  <CheckIcon class="size-5" aria-label="yes" />
                {:else if outcome.value === false}
                  <XIcon class="size-5" aria-label="no" />
                {:else}
                  <MinusIcon class="size-5" aria-label="unknown" />
                {/if}
                {outcome.label}
              </span>
              {#if r.pi != null}
                <span class="text-muted-foreground"
                  >π <span class="font-mono text-sm text-foreground"
                    >{fmt(r.pi, 2)}</span
                  ></span
                >
              {/if}
            </div>
            {#if typeof r.details?.rationale === "string"}
              <p class="mt-2 text-xs text-muted-foreground">
                {r.details.rationale}
              </p>
            {/if}
            {#if Array.isArray(r.details?.unparsed_lines) && r.details.unparsed_lines.length}
              <details class="mt-2 text-xs">
                <summary class="cursor-pointer text-muted-foreground">
                  {r.details.unparsed_lines.length} unrecognized line(s)
                </summary>
                <pre
                  class="mt-1 overflow-auto font-mono">{r.details.unparsed_lines.join(
                    "\n",
                  )}</pre>
              </details>
            {/if}
          {:else if r.status === "ok"}
            <dl class="mt-2 grid grid-cols-3 gap-2 text-xs">
              <div>
                <dt class="text-muted-foreground">
                  Raw value{#if r.calibration_status === "stale"}
                    (uncalibrated){/if}
                </dt>
                <dd class="font-mono text-sm">{fmt(r.raw_value)}</dd>
              </div>
              <div>
                <dt class="text-muted-foreground">Threshold</dt>
                <dd class="font-mono text-sm">{fmt(r.threshold)}</dd>
              </div>
              <div>
                <dt class="text-muted-foreground">
                  <Tooltip.Root>
                    <Tooltip.Trigger class="underline decoration-dotted"
                      >π</Tooltip.Trigger
                    >
                    <Tooltip.Content class="max-w-64">
                      Probability that the diagram is correct given the
                      decision, from the calibrated classifier rates: π = (PPV −
                      FPR)/(TPR − FPR).
                    </Tooltip.Content>
                  </Tooltip.Root>
                </dt>
                <dd class="font-mono text-sm">{fmt(r.pi, 2)}</dd>
              </div>
            </dl>
            {#if r.raw_value != null && r.threshold != null && r.raw_value <= 1}
              <div
                class="relative mt-2 h-1.5 rounded-full bg-muted"
                aria-hidden="true"
              >
                <div
                  class="absolute inset-y-0 left-0 rounded-full {r.decision
                    ? 'bg-green-600'
                    : 'bg-red-500'}"
                  style="width: {Math.max(0, Math.min(1, r.raw_value)) * 100}%"
                ></div>
                <div
                  class="absolute -inset-y-0.5 w-0.5 bg-foreground"
                  style="left: {r.threshold * 100}%"
                ></div>
              </div>
            {/if}
            {#if typeof r.details?.rationale === "string"}
              <p class="mt-2 text-xs text-muted-foreground">
                {r.details.rationale}
              </p>
            {/if}
            {#if Array.isArray(r.details?.unparsed_lines) && r.details.unparsed_lines.length}
              <details class="mt-2 text-xs">
                <summary class="cursor-pointer text-muted-foreground">
                  {r.details.unparsed_lines.length} unrecognized line(s)
                </summary>
                <pre
                  class="mt-1 overflow-auto font-mono">{r.details.unparsed_lines.join(
                    "\n",
                  )}</pre>
              </details>
            {/if}
          {:else if r.error}
            <p class="mt-1 text-xs text-muted-foreground">{r.error}</p>
          {/if}
        </div>
      {/each}
    </section>
  {/each}

  {#if heuristicsPending && !heuristics}
    <section class="grid gap-2">
      <h3
        class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
      >
        Heuristics (intrinsic · structural)
      </h3>
      <p
        class="inline-flex items-center gap-1 text-xs text-muted-foreground"
        data-testid="metric-pending"
      >
        <LoaderIcon class="size-3.5 animate-spin" /> computing…
      </p>
    </section>
  {/if}
  {#if heuristics}
    <section class="grid gap-2">
      <h3
        class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
      >
        Heuristics (intrinsic · structural)
      </h3>
      {#if heuristics.status !== "ok"}
        <p class="text-xs text-muted-foreground">
          {heuristics.error ?? heuristics.status}
        </p>
      {:else}
        <div class="rounded-lg border">
          <Table.Root>
            <Table.Header>
              <Table.Row>
                <Table.Head class="h-8 text-xs">Heuristic</Table.Head>
                <Table.Head class="h-8 text-right text-xs">Value</Table.Head>
                <Table.Head class="h-8 text-right text-xs"
                  >Expert median</Table.Head
                >
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {#each heuristics.heuristics ?? [] as h (h.name)}
                <Table.Row>
                  <Table.Cell class="py-1.5 font-mono text-xs">
                    {h.name}
                    {#if h.direction === "higher_better"}<span
                        class="text-muted-foreground"
                        title="higher is better">↑</span
                      >
                    {:else if h.direction === "lower_better"}<span
                        class="text-muted-foreground"
                        title="lower is better">↓</span
                      >{/if}
                  </Table.Cell>
                  <Table.Cell
                    class="py-1.5 text-right font-mono text-xs {heuristicFlag(
                      h,
                    )}">{fmt(h.value)}</Table.Cell
                  >
                  <Table.Cell
                    class="py-1.5 text-right font-mono text-xs text-muted-foreground"
                  >
                    {fmt(h.expert_median)}
                  </Table.Cell>
                </Table.Row>
              {/each}
            </Table.Body>
          </Table.Root>
        </div>
      {/if}
    </section>
  {/if}
  <p class="text-xs text-muted-foreground">
    {#if report.calibration_version}Calibration {report.calibration_version} ·{/if}
    {formatDateTime(report.created_at)}
  </p>
</div>
