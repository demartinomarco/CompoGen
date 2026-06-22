export type DatasetItem = {
  value: string;
  label: string;
  group: "Polimi" | "Lissa";
  specification: string;
  referenceDiagram: string;
};

export type ModelOption = {
  value: string;
  label: string;
  group: "Gemma 3" | "Qwen 3";
};
