import type { ModelOption } from "../types";

export const models = [
  {
    value: "Qwen3.6-27B-Q4_K_M",
    label: "Qwen 3.6 27B Q4_K_M",
    group: "Qwen 3.6",
    modelPath: "./models/Qwen3.6-27B-Q4_K_M.gguf",
  },
] satisfies ModelOption[];

export const modelGroups = ["Qwen 3.6"] as const;
