import type {
  BackendDatasetItem,
  BackendModel,
  DatasetItem,
  ModelOption,
} from "../types";

export async function loadAvailableModels(): Promise<ModelOption[]> {
  const models = await fetchJson<BackendModel[]>("/api/diagrams/models");
  return models.map(toModelOption);
}

export async function loadDatasetItems(): Promise<DatasetItem[]> {
  const items = await fetchJson<BackendDatasetItem[]>(
    "/api/diagrams/dataset-items",
  );
  return items.map(toDatasetItem);
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    headers: { accept: "application/json" },
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed with status ${response.status}`);
  }

  return (await response.json()) as T;
}

function toModelOption(model: BackendModel): ModelOption {
  return {
    value: `${model.model_host}:${model.model}`,
    label: model.name,
    group: model.group,
    location: model.location,
    modelHost: model.model_host,
    model: model.model,
  };
}

function toDatasetItem(item: BackendDatasetItem): DatasetItem {
  return {
    value: item.id,
    label: item.name,
    group: item.group,
    specification: item.specification,
    referenceDiagram: item.reference_diagram,
  };
}
