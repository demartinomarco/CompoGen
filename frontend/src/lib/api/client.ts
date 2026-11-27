/**
 * Browser-side API client. Every call goes to the SvelteKit BFF (`/api/v1/*`), which adds the session
 * from the httpOnly cookie and forwards to the gateway. Typed from the generated OpenAPI types.
 */
import createClient from "openapi-fetch";
import type { paths } from "./types";
import type { DatasetInfo, ItemDetail, ItemSummary } from "./schema";
import { errorDetail } from "./errors";

export const api = createClient<paths>({ baseUrl: "/api" });

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly body?: unknown,
  ) {
    super(message);
  }
}

/** Unwraps an openapi-fetch result or throws an ApiError with a readable message. */
export function unwrap<T>(result: {
  data?: T;
  error?: unknown;
  response: Response;
}): T {
  if (result.error !== undefined || !result.response.ok) {
    const status = result.response.status;
    let message = errorDetail(result.error, `Request failed (${status}).`);
    if (status === 401) message = "Please log in first.";
    if (status === 429) {
      const retry = result.response.headers.get("retry-after");
      message = `Rate limit reached.${retry ? ` Retry in ${retry} s.` : ""}`;
    }
    throw new ApiError(message, status, result.error);
  }
  return result.data as T;
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`, {
    headers: { accept: "application/json" },
  });
  const body = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      errorDetail(body, `Request failed (${response.status}).`),
      response.status,
      body,
    );
  return body as T;
}

/** G1 (not in the contract): dataset list. */
export const listDatasets = () => getJson<DatasetInfo[]>("/v1/datasets");
/** G1 (not in the contract): items of a dataset. */
export const listItems = (dataset?: string) =>
  getJson<ItemSummary[]>(
    `/v1/items${dataset ? `?dataset=${encodeURIComponent(dataset)}` : ""}`,
  );

export async function getItem(itemId: string): Promise<ItemDetail> {
  return unwrap(
    await api.GET("/v1/items/{item_id}", {
      params: { path: { item_id: itemId } },
    }),
  );
}

/** Picks a random dataset item (from `dataset`, or from a random dataset) and loads it. */
export async function randomItem(dataset?: string): Promise<ItemDetail> {
  let pool = await listItems(dataset);
  if (!dataset) {
    const datasets = [...new Set(pool.map((i) => i.dataset))];
    const chosen = datasets[Math.floor(Math.random() * datasets.length)];
    pool = pool.filter((i) => i.dataset === chosen);
  }
  if (!pool.length) throw new ApiError("No dataset items available.", 404);
  const pick = pool[Math.floor(Math.random() * pool.length)];
  return getItem(pick.item_id);
}
