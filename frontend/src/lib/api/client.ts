/**
 * Browser-side API client. Every call goes to the SvelteKit BFF (`/api/v1/*`), which adds the session
 * from the httpOnly cookie and forwards to the gateway. Typed from the generated OpenAPI types.
 */
import createClient from "openapi-fetch";
import type { paths } from "./types";
import type { DatasetInfo, ItemDetail } from "./schema";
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

export async function getItem(
  itemId: string,
  opts?: { includeVariants?: boolean },
): Promise<ItemDetail> {
  return unwrap(
    await api.GET("/v1/items/{item_id}", {
      params: {
        path: { item_id: itemId },
        query: opts?.includeVariants ? { include_variants: true } : undefined,
      },
    }),
  );
}

/**
 * Picks a random dataset item (from `dataset`, or from a random dataset) out of the `GET /v1/datasets`
 * listing and loads it.
 */
export async function randomItem(
  datasets: DatasetInfo[],
  dataset?: string,
): Promise<ItemDetail> {
  const nonEmpty = datasets.filter((d) => d.items.length > 0);
  const chosen = dataset
    ? nonEmpty.find((d) => d.name === dataset)
    : nonEmpty[Math.floor(Math.random() * nonEmpty.length)];
  if (!chosen) throw new ApiError("No dataset items available.", 404);
  const pick = chosen.items[Math.floor(Math.random() * chosen.items.length)];
  return getItem(pick.id);
}
