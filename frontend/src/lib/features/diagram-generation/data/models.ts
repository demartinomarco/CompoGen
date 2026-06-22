import type { ModelOption } from "../types";

export const models = [
  { value: "gemma-3-4b", label: "Gemma 3 4B", group: "Gemma 3" },
  { value: "gemma-3-8b", label: "Gemma 3 8B", group: "Gemma 3" },
  { value: "gemma-3-16b", label: "Gemma 3 16B", group: "Gemma 3" },
  { value: "qwen-3-4b", label: "Qwen 3 4B", group: "Qwen 3" },
  { value: "qwen-3-8b", label: "Qwen 3 8B", group: "Qwen 3" },
  { value: "qwen-3-16b", label: "Qwen 3 16B", group: "Qwen 3" },
] satisfies ModelOption[];

export const modelGroups = ["Gemma 3", "Qwen 3"] as const;
