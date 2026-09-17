import type {
  BackendDatasetItem,
  BackendModel,
  DatasetItem,
  ModelOption,
} from "../types";

/**
 * Fetches the list of available AI models from the backend API.
 *
 * @returns A promise that resolves to an array of model options for selection.
 */
export async function loadAvailableModels(): Promise<ModelOption[]> {
  const models = await fetchJson<BackendModel[]>("/api/diagrams/models");
  return models.map(toModelOption);
}

/**
 * Fetches the list of available dataset items from the backend API.
 *
 * @returns A promise that resolves to an array of dataset items.
 */
export async function loadDatasetItems(): Promise<DatasetItem[]> {
  const items = await fetchJson<BackendDatasetItem[]>(
    "/api/diagrams/dataset-items",
  );
  return items.map(toDatasetItem);
}

/**
 * Helper function to fetch and parse JSON from a given URL.
 *
 * @param url - The endpoint to fetch data from.
 * @returns The parsed JSON response of type T.
 * @throws Error if the network request fails or returns a non-OK status.
 */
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

/**
 * Maps a backend model entity to a frontend ModelOption.
 *
 * @param model - The raw model data from the backend.
 * @returns A formatted model option compatible with UI selectors.
 */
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

/**
 * Maps a backend dataset item entity to a frontend DatasetItem.
 *
 * @param item - The raw dataset item data from the backend.
 * @returns A formatted dataset item compatible with the UI.
 */
function toDatasetItem(item: BackendDatasetItem): DatasetItem {
  return {
    value: item.id,
    label: item.name,
    group: item.group,
    specification: item.specification,
    referenceDiagram: item.reference_diagram,
  };
}
