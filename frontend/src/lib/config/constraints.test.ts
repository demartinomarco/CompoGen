import { describe, expect, it } from "vitest";
import capabilitiesFixture from "$lib/server/mock/fixtures/capabilities.json";
import metricsFixture from "$lib/server/mock/fixtures/metrics.json";
import type { CapabilitiesResponse, MetricsCatalog } from "$lib/api/schema";
import {
  agenticThinking,
  coerceConfig,
  defaultMaxTokens,
  controlStates,
  defaultGenerationConfig,
  normalizeConfig,
  validateConfig,
  type GenerationConfig,
} from "./constraints";

const base = capabilitiesFixture as unknown as CapabilitiesResponse;
const caps: CapabilitiesResponse = {
  ...base,
  models: [
    ...base.models,
    {
      location: "local",
      model_host: "llamacpp",
      group: "gemma",
      name: "PT",
      model: "pt-model",
      supports_system_prompt: false,
      supports_thinking: false,
      supports_tools: false,
      supports_gcd: true,
      prompt_formats: ["text"],
      embedding: false,
      available: true,
      unverified: false,
      visible: true,
    },
    {
      location: "remote",
      model_host: "gemini",
      group: "gemini",
      name: "Gemini",
      model: "gemini-x",
      supports_system_prompt: true,
      supports_thinking: true,
      supports_tools: true,
      supports_gcd: false,
      prompt_formats: ["chat"],
      embedding: false,
      available: true,
      unverified: true,
      visible: true,
    },
    {
      // A local chat model without system-prompt and GCD support (the
      // muse-glimmer shape): the adjustment notes must name these gaps
      // instead of the generic rule texts.
      location: "local",
      model_host: "llamacpp",
      group: "muse",
      name: "Muse Glimmer 30B (Q8)",
      model: "muse-glimmer-30b",
      supports_system_prompt: false,
      supports_thinking: true,
      supports_tools: true,
      supports_gcd: false,
      prompt_formats: ["chat", "text"],
      embedding: false,
      available: true,
      unverified: false,
      visible: true,
    },
  ],
};

function config(
  mutate: (c: GenerationConfig) => void,
  model = "qwen3.5-9b",
): GenerationConfig {
  const c = defaultGenerationConfig(caps);
  const m = caps.models.find((x) => x.model === model)!;
  c.model = { host: m.model_host, model: m.model, location: m.location };
  mutate(c);
  return c;
}

describe("defaults", () => {
  it("uses the catalog's default generation model", () => {
    expect(defaultGenerationConfig(caps).model.model).toBe("qwen3.5-9b");
  });

  it("defaults to chat, 1-shot, grammar prompting and GCD where the model allows it", () => {
    const c = defaultGenerationConfig(caps);
    expect(c.prompting.format).toBe("chat");
    expect(c.prompting.few_shot).toMatchObject({
      enabled: true,
      k: 1,
      selection: "random",
    });
    expect(c.prompting.grammar_prompting).toBe(true);
    expect(c.prompting.gcd).toBe(true); // qwen3.5-9b: llama.cpp with GCD
    expect(coerceConfig(c, caps).adjustments).toEqual([]);
    expect(validateConfig(c, caps)).toEqual([]);
  });

  it("prefills decoding with the effective defaults (G7)", () => {
    const c = defaultGenerationConfig(caps);
    expect(c.decoding.temperature).toBe(0); // the client's greedy baseline
    // G12: the backend's default output cap (no thinking), not the whole context.
    expect(c.decoding.max_tokens).toBe(caps.limits!.default_max_tokens);
  });
});

describe("controlStates", () => {
  it("disables CoT for models without thinking, with the rule description as reason", () => {
    const states = controlStates(
      config(() => {}, "qwen2.5-7b-instruct"),
      caps,
    );
    expect(states.cot.disabled).toBe(true);
    expect(states.cot.rule).toBe("cot_requires_thinking");
    expect(states.cot.reason).toBe(
      caps.rules.find((r) => r.id === "cot_requires_thinking")!.description,
    );
    expect(states.agentic.disabled).toBe(false);
  });

  it("text-only models: no system prompt, CoT or agentic", () => {
    const states = controlStates(
      config(() => {}, "pt-model"),
      caps,
    );
    expect(states.system_prompt.rule).toBe("text_only_model");
    expect(states.cot.rule).toBe("text_only_model");
    expect(states.agentic.rule).toBe("text_only_model");
    expect(states["format.chat"].disabled).toBe(true);
  });

  it("GCD: only llama.cpp models with supports_gcd, and not with CoT or agentic", () => {
    expect(
      controlStates(
        config(() => {}, "gemini-x"),
        caps,
      ).gcd.rule,
    ).toBe("gcd_requires_llamacpp");
    expect(
      controlStates(
        config(() => {}, "gpt-oss-20b"),
        caps,
      ).gcd.disabled,
    ).toBe(true);
    expect(
      controlStates(
        config((c) => (c.prompting.cot.enabled = true)),
        caps,
      ).gcd.rule,
    ).toBe("gcd_not_with_cot");
    expect(
      controlStates(
        config((c) => (c.agentic.enabled = true)),
        caps,
      ).gcd.rule,
    ).toBe("gcd_not_with_agentic");
  });

  it("agentic needs the chat format", () => {
    const states = controlStates(
      config((c) => (c.prompting.format = "text")),
      caps,
    );
    expect(states.agentic.rule).toBe("agentic_requires_chat");
  });

  it("CoT needs the chat format (backend rule cot_requires_chat)", () => {
    const c = config((c) => {
      c.prompting.format = "text";
      c.prompting.cot.enabled = true;
    });
    expect(controlStates(c, caps).cot.rule).toBe("cot_requires_chat");
    expect(validateConfig(c, caps).map((v) => v.rule)).toContain(
      "cot_requires_chat",
    );
  });
});

describe("coerceConfig", () => {
  it("turning CoT on with the default GCD turns GCD off, with the reason", () => {
    const { config: out, adjustments } = coerceConfig(
      config((c) => (c.prompting.cot.enabled = true)),
      caps,
    );
    expect(out.prompting.cot.enabled).toBe(true);
    expect(out.prompting.gcd).toBe(false);
    expect(adjustments.map((a) => a.rule)).toEqual(["gcd_not_with_cot"]);
  });

  it("adjustment notes name the model's actual gaps (local, no sys prompt / no GCD)", () => {
    const { config: out, adjustments } = coerceConfig(
      config((c) => {
        c.prompting.system_prompt = true;
        c.prompting.gcd = true;
      }, "muse-glimmer-30b"),
      caps,
    );
    const sys = adjustments.find((a) => a.field === "prompting.system_prompt");
    const gcd = adjustments.find((a) => a.field === "prompting.gcd");
    expect(sys?.message).toBe(
      "This model does not support system prompts — the prompt is off.",
    );
    expect(gcd?.message).toBe(
      "Grammar-constrained decoding is not available for this model — grammar prompting is used instead.",
    );
    expect(out.prompting.system_prompt).toBeFalsy();
    expect(out.prompting.gcd).toBe(false);
  });

  it("API models keep the GCD rule text (the API caveat applies to them)", () => {
    const { adjustments } = coerceConfig(
      config((c) => (c.prompting.gcd = true), "gemini-x"),
      caps,
    );
    const gcd = adjustments.find((a) => a.field === "prompting.gcd");
    expect(gcd?.message).toBe(
      caps.rules.find((r) => r.id === "gcd_requires_llamacpp")!.description,
    );
  });

  it("migrates RAG alone (few-shot off) to similar, CoT included (no adjustment)", () => {
    const { config: out, adjustments } = coerceConfig(
      config((c) => {
        c.prompting.few_shot = {
          ...c.prompting.few_shot,
          enabled: false,
          k: 0,
        };
        c.prompting.gcd = false;
        c.prompting.rag = {
          ...c.prompting.rag,
          enabled: true,
          k: 5,
          mode: "semantic",
        };
        c.prompting.cot.enabled = true;
      }),
      caps,
    );
    // The Examples section presents one choice: RAG alone becomes "similar" —
    // few-shot on with k = rag.k (clamped to the few-shot range), selection
    // following the RAG mode. rag.k stays untouched (inert), CoT keeps its layout.
    expect(out.prompting.few_shot.enabled).toBe(true);
    expect(out.prompting.few_shot.k).toBe(caps.limits?.few_shot_k_max ?? 3);
    expect(out.prompting.few_shot.selection).toBe("semantic");
    expect(out.prompting.rag.k).toBe(5);
    expect(out.prompting.cot.enabled).toBe(true);
    expect(adjustments).toEqual([]);
  });

  it("moves the effective dataset filter to few_shot.datasets when RAG is on", () => {
    const { config: out } = coerceConfig(
      config((c) => {
        c.prompting.rag.enabled = true;
        c.prompting.rag.datasets = ["SE-II"];
      }),
      caps,
    );
    expect(out.prompting.few_shot.datasets).toEqual(["SE-II"]);
  });

  it("keeps an explicit empty dataset list", () => {
    const { config: out } = coerceConfig(
      config((c) => {
        c.prompting.few_shot.datasets = [];
      }),
      caps,
    );
    // [] is a reachable, deliberate state: it warns in the form and the
    // few_shot_requires_dataset violation disables Generate until one is
    // picked again — coercion must not silently "fix" it to all.
    expect(out.prompting.few_shot.datasets).toEqual([]);
  });

  it("keeps few_shot.datasets when it is set", () => {
    const { config: out } = coerceConfig(
      config((c) => {
        c.prompting.few_shot.datasets = ["SE-I"];
        c.prompting.rag.enabled = true;
        c.prompting.rag.datasets = ["SE-II"];
      }),
      caps,
    );
    expect(out.prompting.few_shot.datasets).toEqual(["SE-I"]);
  });

  it("forces the RAG retrieval target to the specification (no adjustment)", () => {
    const { config: out, adjustments } = coerceConfig(
      config((c) => {
        c.prompting.rag.enabled = true;
        c.prompting.rag.target = "diagram";
      }),
      caps,
    );
    expect(out.prompting.rag.target).toBe("spec");
    expect(adjustments.map((a) => a.rule)).not.toContain("rag_target");
  });

  it("few-shot with k = 0 is turned off; selection is random without RAG", () => {
    const { config: out, adjustments } = coerceConfig(
      config((c) => {
        c.prompting.few_shot.enabled = true;
        c.prompting.few_shot.k = 0;
      }),
      caps,
    );
    expect(out.prompting.few_shot.enabled).toBe(false);
    expect(out.prompting.few_shot.selection).toBe("random");
    expect(adjustments.map((a) => a.rule)).toContain("few_shot_k_zero");
  });

  it("switching to a model without thinking turns CoT off; CoT turns GCD off", () => {
    const withCot = config((c) => {
      c.prompting.cot.enabled = true;
      c.prompting.gcd = true;
    });
    const first = coerceConfig(withCot, caps);
    expect(first.config.prompting.gcd).toBe(false);
    expect(first.config.prompting.cot.enabled).toBe(true);

    const switched = structuredClone(first.config);
    switched.model = {
      host: "llamacpp",
      model: "qwen2.5-7b-instruct",
      location: "local",
    };
    const second = coerceConfig(switched, caps);
    expect(second.config.prompting.cot.enabled).toBe(false);
    expect(second.adjustments.map((a) => a.rule)).toContain(
      "cot_requires_thinking",
    );
  });

  it("clamps max_tokens to the model's context size, with an adjustment (G7)", () => {
    const { config: out, adjustments } = coerceConfig(
      config((c) => (c.decoding.max_tokens = 999_999_999)),
      caps,
    );
    const m = caps.models.find((x) => x.model === "qwen3.5-9b")!;
    expect(out.decoding.max_tokens).toBe(m.context_size);
    expect(adjustments.map((a) => a.rule)).toContain(
      "max_tokens_within_context",
    );
  });

  it("clamps k values to the limits", () => {
    const { config: out } = coerceConfig(
      config((c) => {
        c.prompting.few_shot = { ...c.prompting.few_shot, enabled: true, k: 9 };
        c.prompting.rag.k = 0;
      }),
      caps,
    );
    expect(out.prompting.few_shot.k).toBe(caps.limits?.few_shot_k_max ?? 3);
    expect(out.prompting.rag.k).toBe(caps.limits?.rag_k_min ?? 1);
  });
});

describe("normalizeConfig", () => {
  it("treats null temperature/max_tokens as unset and fills the defaults (G7)", () => {
    const n = normalizeConfig(
      {
        model: { host: "llamacpp", model: "qwen3.5-9b", location: null },
        decoding: { temperature: null, max_tokens: null, seed: 0 },
      },
      caps,
    );
    expect(n.decoding.temperature).toBe(0);
    expect(n.decoding.max_tokens).toBe(caps.limits!.default_max_tokens);
  });
});

describe("validateConfig", () => {
  it("blocks generation when the example filter selects no dataset", () => {
    const violations = validateConfig(
      config((c) => {
        c.prompting.few_shot.datasets = [];
      }),
      caps,
    );
    expect(violations.map((v) => v.rule)).toContain(
      "few_shot_requires_dataset",
    );
    // The default filter (null) selects everything and is fine.
    expect(
      validateConfig(
        config((c) => {
          c.prompting.few_shot.datasets = null;
        }),
        caps,
      ).map((v) => v.rule),
    ).not.toContain("few_shot_requires_dataset");
  });

  it("reports what the backend would reject", () => {
    const violations = validateConfig(
      config((c) => {
        c.prompting.gcd = false;
        c.prompting.cot.enabled = true;
        // The G7 prefill (the default model's context) is out of range for this model; in the
        // real flow coerceConfig clamps it when the model is switched.
        c.decoding.max_tokens = null;
      }, "qwen2.5-7b-instruct"),
      caps,
    );
    expect(violations.map((v) => v.rule)).toEqual(["cot_requires_thinking"]);
    expect(
      validateConfig(
        config(() => {}),
        caps,
      ),
    ).toEqual([]);
    expect(
      validateConfig(
        config(
          (c) =>
            (c.model = { host: "llamacpp", model: "nope", location: null }),
        ),
        caps,
      )[0].rule,
    ).toBe("model_known");
  });
});

describe("agent metrics that need a reference", () => {
  const catalog = metricsFixture as unknown as MetricsCatalog;
  const has = (rules: string[]) =>
    expect(rules).toContain("agentic_metric_needs_reference");

  it("blocks Generate when an explicitly selected metric needs a reference", () => {
    const violations = validateConfig(
      config((c) => {
        c.agentic.enabled = true;
        c.agentic.metrics = ["embedding_reference"];
      }),
      caps,
      catalog,
    );
    has(violations.map((v) => v.rule));
  });

  it("clears once the reference diagram is provided", () => {
    const violations = validateConfig(
      config((c) => {
        c.agentic.enabled = true;
        c.agentic.metrics = ["embedding_reference"];
        c.agentic.reference_diagram = "@startuml A -> B @enduml";
      }),
      caps,
      catalog,
    );
    expect(violations.map((v) => v.rule)).not.toContain(
      "agentic_metric_needs_reference",
    );
  });

  it("the default selection excludes the reference-needing metrics (G20)", () => {
    // metrics stays null: the effective default is the suite without the
    // extrinsic metrics (embedding_reference, llm_judge_reference,
    // graph_similarity are opt-in), so an unset selection can never violate.
    const violations = validateConfig(
      config((c) => (c.agentic.enabled = true)),
      caps,
      catalog,
    );
    expect(violations.map((v) => v.rule)).not.toContain(
      "agentic_metric_needs_reference",
    );
  });

  it("stays clear when the selection avoids the dead metrics", () => {
    const violations = validateConfig(
      config((c) => {
        c.agentic.enabled = true;
        c.agentic.metrics = ["syntax", "heuristics"];
      }),
      caps,
      catalog,
    );
    expect(violations.map((v) => v.rule)).not.toContain(
      "agentic_metric_needs_reference",
    );
  });

  it("ignores the selection when agentic mode is off", () => {
    const violations = validateConfig(
      config((c) => {
        c.agentic.metrics = ["embedding_reference"];
      }),
      caps,
      catalog,
    );
    expect(violations.map((v) => v.rule)).not.toContain(
      "agentic_metric_needs_reference",
    );
  });

  it("resolves needs_reference from agent_metrics without the catalog", () => {
    // codebleu needs a reference per caps.agent_metrics; without the catalog
    // the explicit list alone still answers the question.
    const violations = validateConfig(
      config((c) => {
        c.agentic.enabled = true;
        c.agentic.metrics = ["codebleu"];
      }),
      caps,
    );
    has(violations.map((v) => v.rule));
  });
});

describe("agentic mode (G4+G5)", () => {
  const prompting = (c: GenerationConfig) => {
    c.prompting.few_shot.enabled = true;
    c.prompting.rag.enabled = true;
    c.prompting.gcd = false;
    c.prompting.cot.enabled = true;
  };

  it("turns few-shot, RAG and CoT off, with one adjustment each", () => {
    const { config: c, adjustments } = coerceConfig(
      config((c) => {
        prompting(c);
        c.agentic.enabled = true;
      }),
      caps,
    );
    expect(c.prompting.few_shot.enabled).toBe(false);
    expect(c.prompting.rag.enabled).toBe(false);
    expect(c.prompting.cot.enabled).toBe(false);
    expect(
      adjustments
        .filter((a) => a.rule === "agentic_excludes_prompting")
        .map((a) => a.field)
        .sort(),
    ).toEqual([
      "prompting.cot.enabled",
      "prompting.few_shot.enabled",
      "prompting.rag.enabled",
    ]);
    expect(validateConfig(c, caps)).toEqual([]);
  });

  it("disables the few-shot, RAG and CoT controls with the rule as reason", () => {
    const states = controlStates(
      config((c) => (c.agentic.enabled = true)),
      caps,
    );
    for (const id of ["few_shot", "rag", "cot"] as const) {
      expect(states[id]).toMatchObject({
        disabled: true,
        rule: "agentic_excludes_prompting",
      });
    }
  });

  it("keeps the prompting techniques when the model cannot run agentic mode", () => {
    const { config: c, adjustments } = coerceConfig(
      config((c) => {
        c.prompting.few_shot.enabled = true;
        c.agentic.enabled = true;
      }, "pt-model"),
      caps,
    );
    expect(c.agentic.enabled).toBe(false);
    expect(c.prompting.few_shot.enabled).toBe(true);
    expect(adjustments.map((a) => a.rule)).not.toContain(
      "agentic_excludes_prompting",
    );
  });

  it("leaves the controls enabled without agentic mode", () => {
    const states = controlStates(
      config(() => {}),
      caps,
    );
    expect(states.few_shot.disabled).toBe(false);
    expect(states.rag.disabled).toBe(false);
  });

  it("thinking follows the model unless set explicitly", () => {
    const gemini = caps.models.find((m) => m.model === "gemini-x");
    const on = config((c) => (c.agentic.enabled = true), "gemini-x");
    expect(agenticThinking(on, gemini)).toBe(true);
    expect(
      agenticThinking(
        { ...on, agentic: { ...on.agentic, thinking: false } },
        gemini,
      ),
    ).toBe(false);
    expect(
      agenticThinking(
        config(() => {}, "gemini-x"),
        gemini,
      ),
    ).toBe(false);
    // Tools without thinking: agentic mode runs, but the agent does not think.
    const noThink = caps.models.find((m) => m.model === "qwen2.5-7b-instruct");
    expect(
      agenticThinking(
        config((c) => (c.agentic.enabled = true), "qwen2.5-7b-instruct"),
        noThink,
      ),
    ).toBe(false);
    const pt = caps.models.find((m) => m.model === "pt-model");
    expect(
      agenticThinking(
        config((c) => (c.agentic.enabled = true), "pt-model"),
        pt,
      ),
    ).toBe(false);
  });
});

describe("default output cap (G12)", () => {
  const limits = caps.limits!;

  it("is higher with CoT or agent thinking, within the context", () => {
    const plain = config(() => {});
    expect(defaultMaxTokens(plain, caps)).toBe(limits.default_max_tokens);
    const cot = config((c) => {
      c.prompting.gcd = false;
      c.prompting.cot.enabled = true;
    });
    const m = caps.models.find((x) => x.model === "qwen3.5-9b")!;
    expect(defaultMaxTokens(cot, caps)).toBe(
      Math.min(limits.default_max_tokens_thinking!, m.context_size ?? Infinity),
    );
    const agent = config((c) => (c.agentic.enabled = true));
    expect(defaultMaxTokens(agent, caps)).toBe(defaultMaxTokens(cot, caps));
  });

  it("is null for API models (the backend does not apply it)", () => {
    expect(
      defaultMaxTokens(
        config(() => {}, "gemini-x"),
        caps,
      ),
    ).toBeNull();
  });

  it("normalizeConfig derives it from the config's own model and thinking", () => {
    const n = normalizeConfig(
      {
        model: { host: "llamacpp", model: "qwen3.5-9b", location: null },
        prompting: { cot: { enabled: true } } as never,
        decoding: { max_tokens: null, seed: 0 },
      },
      caps,
    );
    expect(n.decoding.max_tokens).toBe(defaultMaxTokens(n, caps));
    expect(n.decoding.max_tokens).toBeGreaterThan(limits.default_max_tokens!);
  });
});
