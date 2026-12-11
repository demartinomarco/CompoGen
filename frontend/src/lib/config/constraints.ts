/**
 * Client-side mirror of the backend constraint resolver (`uml_generator/domains/constraints.py`,
 * PLAN §3.5). The backend stays the source of truth (it rejects invalid requests with 422 and reports
 * coercions as `adjustments`); this module only lets the config panel disable invalid controls, explain
 * why (rule descriptions come from `GET /v1/capabilities`) and apply the same coercions before sending.
 */
import type {
  Adjustment,
  AgenticSettings,
  CapabilitiesResponse,
  ConstraintRule,
  DecodingConfig,
  GenerationRequest,
  MetricsCatalog,
  ModelCapabilities,
  ModelRef,
  PromptingConfig,
  Violation,
} from "$lib/api/schema";
import type { components } from "$lib/api/types";

type Schemas = components["schemas"];

/** PromptingConfig with every sub-config present (the contract makes them optional). */
export type FullPrompting = PromptingConfig & {
  few_shot: Schemas["FewShotConfig"];
  rag: Schemas["RagConfig"];
  cot: Schemas["CotConfig"];
};

/** The configurable part of a generation request (everything but the specification and leak ids). */
export type GenerationConfig = {
  model: ModelRef;
  prompting: FullPrompting;
  agentic: AgenticSettings;
  decoding: DecodingConfig;
};

/** Fills the optional parts of a (possibly partial) request with the defaults. */
export function normalizeConfig(
  request: Pick<
    GenerationRequest,
    "model" | "prompting" | "agentic" | "decoding"
  >,
  caps: CapabilitiesResponse | null | undefined,
): GenerationConfig {
  const d = defaultGenerationConfig(caps);
  const p: Partial<PromptingConfig> = request.prompting ?? {};
  const config: GenerationConfig = {
    model: request.model ?? d.model,
    prompting: {
      ...d.prompting,
      ...p,
      few_shot: { ...d.prompting.few_shot, ...p.few_shot },
      rag: { ...d.prompting.rag, ...p.rag },
      cot: { ...d.prompting.cot, ...p.cot },
    },
    agentic: { ...d.agentic, ...request.agentic },
    decoding: {
      ...d.decoding,
      ...request.decoding,
      // G7: null means "not set" for the two fields with a concrete UI default — fill the
      // default instead of the stored null, so saved configs show the effective values too.
      temperature: request.decoding?.temperature ?? d.decoding.temperature,
      max_tokens: request.decoding?.max_tokens ?? null,
    },
  };
  // G12: the default cap depends on the config's own model and thinking.
  if (config.decoding.max_tokens == null)
    config.decoding.max_tokens = defaultMaxTokens(config, caps);
  return config;
}

export type FieldState = { disabled: boolean; reason?: string; rule?: string };

/** Controls of the config panel that rules can disable. */
export type ControlId =
  | "format.chat"
  | "format.text"
  | "system_prompt"
  | "cot"
  | "few_shot"
  | "rag"
  | "agentic"
  | "gcd";

export const FEW_SHOT_K_MAX_DEFAULT = 3;

const FALLBACK_REASONS: Record<string, string> = {
  few_shot_requires_dataset:
    "At least one dataset must be selected for the examples.",
  text_only_model:
    "Text-only (pre-trained) models: no system prompt, no CoT, no agentic mode.",
  system_prompt_supported:
    "A system prompt needs chat format and a model that supports system prompts.",
  cot_requires_thinking:
    "CoT is native thinking and needs a model with thinking support.",
  cot_requires_chat: "CoT (native thinking) needs the chat prompt format.",
  agentic_requires_tools: "Agentic mode needs a model with tool support.",
  agentic_requires_chat: "Agentic mode needs the chat prompt format.",
  gcd_requires_llamacpp:
    "Grammar-constrained decoding only for llama.cpp models with GCD support. API models use grammar prompting instead.",
  gcd_not_with_cot: "GCD cannot be combined with CoT.",
  gcd_not_with_agentic: "GCD cannot be combined with agentic mode.",
  agentic_excludes_prompting:
    "Agentic mode turns few-shot, RAG and CoT off: the agent searches the dataset for examples with its tools, and reasons with native thinking between tool calls.",
  agentic_metric_needs_reference:
    "Selected agent metrics need a reference diagram — provide one in the agentic section, or deselect them.",
  prompt_format_supported: "The model does not support this prompt format.",
};

export function ruleReason(
  ruleId: string,
  rules: ConstraintRule[] | undefined,
): string {
  return (
    rules?.find((r) => r.id === ruleId)?.description ??
    FALLBACK_REASONS[ruleId] ??
    ruleId
  );
}

export function findModel(
  caps: Pick<CapabilitiesResponse, "models"> | null | undefined,
  host: string,
  model: string,
): ModelCapabilities | undefined {
  return caps?.models.find((m) => m.model_host === host && m.model === model);
}

/**
 * C24: the label a picker shows for a model — the admin's short ``display_name``
 * when set, else the catalog ``name``. The canonical id stays the value and the
 * full name belongs in the row's ``title`` tooltip.
 */
export function modelDisplayName(
  m: Pick<ModelCapabilities, "name" | "display_name">,
): string {
  return m.display_name || m.name;
}

export function isTextOnly(model: ModelCapabilities): boolean {
  return !(model.prompt_formats ?? []).includes("chat");
}

/** Models that can be used for generation (non-embedding). */
export function generationModels(
  caps: Pick<CapabilitiesResponse, "models"> | null | undefined,
): ModelCapabilities[] {
  return (caps?.models ?? []).filter((m) => !m.embedding);
}

export function defaultGenerationConfig(
  caps: CapabilitiesResponse | null | undefined,
): GenerationConfig {
  const models = generationModels(caps);
  const preferred = caps?.defaults?.generation?.model;
  const model =
    models.find((m) => m.model === preferred && m.available) ??
    models.find((m) => m.available) ??
    models[0];
  const limits = caps?.limits;
  const config: GenerationConfig = {
    model: {
      host: model?.model_host ?? "llamacpp",
      model: model?.model ?? "",
      location: model?.location ?? null,
    },
    prompting: {
      few_shot: {
        enabled: true,
        k: 1,
        selection: "random",
        datasets: null,
      },
      rag: {
        enabled: false,
        k: Math.min(3, limits?.rag_k_max ?? 5),
        mode: "lexical",
        datasets: null,
        target: "spec",
      },
      cot: { enabled: false },
      grammar_prompting: true,
      // Only where the model allows them (GCD: llama.cpp models with GCD support).
      gcd: Boolean(model?.model_host === "llamacpp" && model.supports_gcd),
      format: model && !isTextOnly(model) ? "chat" : null,
      system_prompt: null,
    },
    agentic: {
      enabled: false,
      max_iterations: 4,
      tools: null,
      thinking: null,
      metrics: null,
    },
    // G7: the Decoding inputs are prefilled with the effective defaults so they are visible and
    // editable. temperature 0 is the client baseline (the llama.cpp client always sends 0.0 when
    // the request carries none). G12: max tokens is the backend's default output cap
    // (default_max_tokens, within the context size), no longer the whole context.
    decoding: {
      temperature: 0,
      top_k: null,
      max_tokens: null,
      seed: 0,
    },
  };
  config.decoding.max_tokens = defaultMaxTokens(config, caps);
  return config;
}

/** Disabled state + reason of every rule-driven control for the current config. */
export function controlStates(
  config: GenerationConfig,
  caps: CapabilitiesResponse | null | undefined,
): Record<ControlId, FieldState> {
  const rules = caps?.rules;
  const enabled: FieldState = { disabled: false };
  const off = (rule: string): FieldState => ({
    disabled: true,
    rule,
    reason: ruleReason(rule, rules),
  });
  const model = findModel(caps, config.model.host, config.model.model);
  const states: Record<ControlId, FieldState> = {
    "format.chat": enabled,
    "format.text": enabled,
    system_prompt: enabled,
    cot: enabled,
    few_shot: enabled,
    rag: enabled,
    agentic: enabled,
    gcd: enabled,
  };
  if (!model) return states;

  const formats = model.prompt_formats ?? [];
  const textOnly = isTextOnly(model);
  const format = effectiveFormat(config, model);
  if (!formats.includes("chat"))
    states["format.chat"] = off("prompt_format_supported");
  if (!formats.includes("text"))
    states["format.text"] = off("prompt_format_supported");

  if (textOnly) states.system_prompt = off("text_only_model");
  else if (format !== "chat" || !model.supports_system_prompt)
    states.system_prompt = off("system_prompt_supported");

  if (textOnly) states.cot = off("text_only_model");
  else if (!model.supports_thinking) states.cot = off("cot_requires_thinking");
  else if (format !== "chat") states.cot = off("cot_requires_chat");

  if (textOnly) states.agentic = off("text_only_model");
  else if (!model.supports_tools)
    states.agentic = off("agentic_requires_tools");
  else if (format !== "chat") states.agentic = off("agentic_requires_chat");

  // G4: a (valid) agentic mode replaces the prompting techniques.
  if (config.agentic.enabled && !states.agentic.disabled) {
    const agentic = off("agentic_excludes_prompting");
    if (!states.cot.disabled) states.cot = agentic;
    states.few_shot = agentic;
    states.rag = agentic;
  }

  if (model.model_host !== "llamacpp" || !model.supports_gcd)
    states.gcd = off("gcd_requires_llamacpp");
  else if (config.prompting.cot.enabled) states.gcd = off("gcd_not_with_cot");
  else if (config.agentic.enabled) states.gcd = off("gcd_not_with_agentic");

  return states;
}

export function effectiveFormat(
  config: GenerationConfig,
  model: ModelCapabilities,
): "chat" | "text" {
  if (config.prompting.format) return config.prompting.format;
  return isTextOnly(model) ? "text" : "chat";
}

/**
 * Makes the config valid for the selected model and applies the backend coercions.
 *
 * Returns a new config and the adjustments made (shown to the user). Invalid options are turned off
 * (e.g. CoT on a model without thinking, GCD while CoT is on); the §3.5 coercions are applied exactly
 * as the backend does (agentic ⇒ no few-shot/RAG/CoT, k = 0 ⇒ few-shot off, selection follows RAG).
 */
export function coerceConfig(
  input: GenerationConfig,
  caps: CapabilitiesResponse | null | undefined,
): { config: GenerationConfig; adjustments: Adjustment[] } {
  const config: GenerationConfig = structuredClone(input);
  const adjustments: Adjustment[] = [];
  const rules = caps?.rules;
  const adjust = (
    rule: string,
    field: string,
    old: unknown,
    next: unknown,
    message?: string,
  ) =>
    adjustments.push({
      kind: "adjustment",
      rule,
      field,
      old,
      new: next,
      message: message ?? ruleReason(rule, rules),
    });

  const limits = caps?.limits;
  const fsMax = limits?.few_shot_k_max ?? FEW_SHOT_K_MAX_DEFAULT;
  const p = config.prompting;
  p.few_shot.k = clamp(p.few_shot.k, limits?.few_shot_k_min ?? 0, fsMax);
  p.rag.k = clamp(p.rag.k, limits?.rag_k_min ?? 1, limits?.rag_k_max ?? 5);
  // The Examples section presents one choice (none / random / similar), so a stored
  // "RAG alone" config (few-shot off, RAG on) migrates to "similar": few-shot on
  // with k = rag.k clamped to the few-shot range, selection following the RAG mode.
  // The effective dataset filter moves to few_shot.datasets so the single checklist
  // stays truthful. Silent, like the G3 target migration below.
  if (!p.few_shot.enabled && p.rag.enabled) {
    p.few_shot.enabled = true;
    p.few_shot.k = clamp(p.rag.k, 1, fsMax);
    p.few_shot.selection = p.rag.mode;
  }
  if (p.rag.enabled && p.few_shot.datasets == null && p.rag.datasets != null) {
    p.few_shot.datasets = p.rag.datasets;
  }
  // An explicit empty dataset list is a deliberate state the user can reach:
  // it selects zero examples, the form warns about it, and the
  // few_shot_requires_dataset violation disables Generate until one is picked.
  config.agentic.max_iterations = clamp(
    config.agentic.max_iterations,
    1,
    limits?.agentic_max_iterations_max ?? 16,
  );

  const model = findModel(caps, config.model.host, config.model.model);
  if (model) {
    config.model.location = model.location;
    // G7: an explicit max_tokens beyond the model's context would be rejected by the backend
    // (max_tokens_within_context); clamp it instead and surface the adjustment. Needed because
    // the prefilled default (the old model's context) can exceed a newly selected model's.
    const maxTokens = config.decoding.max_tokens;
    if (
      maxTokens != null &&
      model.context_size != null &&
      maxTokens > model.context_size
    ) {
      adjust(
        "max_tokens_within_context",
        "decoding.max_tokens",
        maxTokens,
        model.context_size,
        `Max tokens clamped to the model's context size (${model.context_size}).`,
      );
      config.decoding.max_tokens = model.context_size;
    }
    const formats = model.prompt_formats ?? [];
    if (p.format && formats.length && !formats.includes(p.format)) {
      adjust("prompt_format_supported", "prompting.format", p.format, null);
      p.format = null;
    }
    // G4: agentic mode turns few-shot, RAG and CoT off (agentic_excludes_prompting), before the
    // CoT checks — exactly as resolve_and_validate. An agentic mode the model cannot run is
    // switched off below instead, and then the prompting techniques are kept.
    if (config.agentic.enabled && !controlStates(config, caps).agentic.disabled)
      excludePromptingForAgentic(config, adjust);
    const states = controlStates(config, caps);
    if (p.system_prompt && states.system_prompt.disabled) {
      adjust(
        states.system_prompt.rule!,
        "prompting.system_prompt",
        true,
        false,
        systemPromptNote(model, states.system_prompt.rule!),
      );
      p.system_prompt = false;
    }
    if (p.cot.enabled && states.cot.disabled) {
      adjust(states.cot.rule!, "prompting.cot.enabled", true, false);
      p.cot.enabled = false;
    }
    if (
      config.agentic.enabled &&
      controlStates(config, caps).agentic.disabled
    ) {
      adjust(
        controlStates(config, caps).agentic.rule!,
        "agentic.enabled",
        true,
        false,
      );
      config.agentic.enabled = false;
    }
    const gcd = controlStates(config, caps).gcd;
    if (p.gcd && gcd.disabled) {
      // A local model without GCD support should not read the rule's
      // "API models" caveat as if it were about it — name the model's
      // actual gap and the fallback instead. API models keep the rule text.
      const note =
        gcd.rule === "gcd_requires_llamacpp" && model.model_host === "llamacpp"
          ? "Grammar-constrained decoding is not available for this model — grammar prompting is used instead."
          : undefined;
      adjust(gcd.rule!, "prompting.gcd", true, false, note);
      p.gcd = false;
    }
  }

  if (!model && config.agentic.enabled)
    excludePromptingForAgentic(config, adjust);

  // §3.5 coercions, identical to resolve_and_validate.
  const fs = p.few_shot;
  const rag = p.rag;
  // G3: the workbench always retrieves against the specifications; the backend keeps the
  // `diagram` target for the experiment plane, but the UI no longer offers it (and stored
  // configs from older versions are migrated silently).
  rag.target = "spec";
  if (fs.enabled && fs.k === 0) {
    adjust(
      "few_shot_k_zero",
      "prompting.few_shot.enabled",
      true,
      false,
      "Few-shot with k = 0 is off.",
    );
    fs.enabled = false;
  }
  const expected = rag.enabled ? rag.mode : "random";
  if (fs.selection !== expected) {
    if (fs.enabled && fs.selection != null) {
      adjust(
        "few_shot_selection_follows_rag",
        "prompting.few_shot.selection",
        fs.selection,
        expected,
        "Few-shot selection is random without RAG and the RAG mode with RAG.",
      );
    }
    fs.selection = expected;
  }
  return { config, adjustments };
}

/**
 * The system-prompt adjustment note. The generic rule texts describe the rule
 * in the abstract ("a model that supports system prompts"); the note names the
 * selected model's actual gap. Phrased per rule so a list of notes does not
 * repeat one opening ("This model does not support …") on every line.
 */
function systemPromptNote(model: ModelCapabilities, rule: string): string {
  if (rule === "text_only_model")
    return "Text-only models cannot take a system prompt — it is off.";
  if (!model.supports_system_prompt)
    return "This model does not support system prompts — the prompt is off.";
  return "System prompts need the chat format — the prompt is off.";
}

/** True when the agent's effective metric selection — the explicit list, or
 * the default suite when it is unset — contains a metric that needs the
 * user's reference diagram while none is set. The backend skips such metrics
 * at runtime (evaluate_diagram reports them in ignored_metrics), so the
 * workbench treats the state as blocking: the form warns next to the list and
 * Generate stays disabled until a reference is provided or the metrics are
 * deselected. G20: the default suite excludes the reference-needing metrics
 * (they are opt-in), so the unset branch can never violate any more — the
 * violation fires only from an explicit pick. The catalog resolves the default
 * suite and needs_reference; without it, only caps.agent_metrics can answer
 * (explicit ids). */
export function agenticMetricsMissingReference(
  config: GenerationConfig,
  caps: CapabilitiesResponse | null | undefined,
  metrics?: MetricsCatalog | null,
): boolean {
  if (!config.agentic.enabled || config.agentic.reference_diagram) return false;
  const catalog = metrics?.metrics;
  const agent = caps?.agent_metrics;
  // The form only offers the metrics the agent may use, so only those can be
  // visibly selected; an id outside that set could not be unchecked anyway.
  const shown = (id: string) => !agent || agent.some((a) => a.id === id);
  const needsReference = (id: string) =>
    catalog?.find((m) => m.id === id)?.needs_reference ??
    agent?.some((a) => a.id === id && a.needs_user_reference) ??
    false;
  const selected = (
    config.agentic.metrics ??
    catalog
      ?.filter((m) => m.in_default_suite && !m.needs_reference)
      .map((m) => m.id) ??
    []
  ).filter(shown);
  return selected.some(needsReference);
}

/** Violations the backend would report (used to block the Generate button). */
export function validateConfig(
  config: GenerationConfig,
  caps: CapabilitiesResponse | null | undefined,
  metrics?: MetricsCatalog | null,
): Violation[] {
  const violations: Violation[] = [];
  if (!caps) return violations;
  const rules = caps.rules;
  const v = (rule: string, field: string) =>
    violations.push({
      kind: "violation",
      rule,
      field,
      message: ruleReason(rule, rules),
    });
  const model = findModel(caps, config.model.host, config.model.model);
  if (!model) {
    v("model_known", "model.model");
    return violations;
  }
  if (model.embedding) v("model_can_generate", "model.model");
  const states = controlStates(config, caps);
  const p = config.prompting;
  if (p.format && states[`format.${p.format}`].disabled)
    v("prompt_format_supported", "prompting.format");
  if (p.system_prompt && states.system_prompt.disabled)
    v(states.system_prompt.rule!, "prompting.system_prompt");
  if (p.cot.enabled && states.cot.disabled)
    v(states.cot.rule!, "prompting.cot.enabled");
  if (config.agentic.enabled && states.agentic.disabled)
    v(states.agentic.rule!, "agentic.enabled");
  if (p.gcd && states.gcd.disabled) v(states.gcd.rule!, "prompting.gcd");
  // An empty dataset filter selects zero examples silently; the user can
  // reach it on purpose, so the form warns next to the checklist and this
  // rule disables Generate (and lists the reason) until one is picked again.
  if (p.few_shot.enabled && p.few_shot.datasets?.length === 0)
    v("few_shot_requires_dataset", "prompting.few_shot.datasets");
  // A metric that needs a reference is dead weight without one: the backend
  // skips it at runtime, so Generate stays blocked until the user provides a
  // reference or deselects. The default suite counts as selected — the form
  // renders it checked — which is why the catalog is consulted.
  if (agenticMetricsMissingReference(config, caps, metrics))
    v("agentic_metric_needs_reference", "agentic.metrics");
  const maxTokens = config.decoding.max_tokens;
  if (
    maxTokens != null &&
    model.context_size != null &&
    maxTokens > model.context_size
  )
    v("max_tokens_within_context", "decoding.max_tokens");
  return violations;
}

function excludePromptingForAgentic(
  config: GenerationConfig,
  adjust: (
    rule: string,
    field: string,
    old: unknown,
    next: unknown,
    message?: string,
  ) => void,
) {
  const p = config.prompting;
  const settings = [
    ["prompting.few_shot.enabled", p.few_shot, "Few-shot"],
    ["prompting.rag.enabled", p.rag, "RAG"],
    ["prompting.cot.enabled", p.cot, "CoT"],
  ] as const;
  for (const [field, setting, label] of settings) {
    if (!setting.enabled) continue;
    adjust(
      "agentic_excludes_prompting",
      field,
      true,
      false,
      `${label} is off in agentic mode.`,
    );
    setting.enabled = false;
  }
}

/**
 * G12: the output cap the backend applies when `decoding.max_tokens` is unset (llama.cpp models
 * only; API models ignore it, so null): default_max_tokens, or default_max_tokens_thinking with
 * CoT or agent thinking, within the model's context size.
 */
export function defaultMaxTokens(
  config: GenerationConfig,
  caps: CapabilitiesResponse | null | undefined,
): number | null {
  const model = findModel(caps, config.model.host, config.model.model);
  if (!model || model.model_host !== "llamacpp") return null;
  const thinking =
    config.prompting.cot.enabled || agenticThinking(config, model);
  const cap = thinking
    ? (caps?.limits?.default_max_tokens_thinking ?? 16384)
    : (caps?.limits?.default_max_tokens ?? 4096);
  return model.context_size ? Math.min(cap, model.context_size) : cap;
}

/** Whether the agent thinks between tool calls: `agentic.thinking`, or the model's support. */
export function agenticThinking(
  config: GenerationConfig,
  model: ModelCapabilities | undefined,
): boolean {
  if (!config.agentic.enabled) return false;
  return config.agentic.thinking ?? Boolean(model?.supports_thinking);
}

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, Math.round(value)));
}
