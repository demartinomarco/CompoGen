import type { ModelOption } from "../types";

/**
 * List of available LLM models configured for diagram generation.
 * Each entry specifies the model identifier, display label, grouping, and local path to the GGUF file.
 */
export const models = [
  {
    value: "Qwen3.6-27B-Q4_K_M",
    label: "Qwen 3.6 27B Q4_K_M",
    group: "Qwen 3.6",
    modelPath: "./models/Qwen3.6-27B-Q4_K_M.gguf",
  },
] satisfies ModelOption[];

/**
 * The set of unique model group identifiers used for categorization and filtering in the UI.
 */
export const modelGroups = ["Qwen 3.6"] as const;
