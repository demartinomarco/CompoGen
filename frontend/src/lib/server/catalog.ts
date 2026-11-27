/** Loads the catalog data shared by Generate, Evaluate and Search (server-side, in parallel). */
import type {
  CapabilitiesResponse,
  DatasetInfo,
  MetricsCatalog,
} from "$lib/api/schema";
import { errorDetail } from "$lib/api/errors";
import { gatewayFetch } from "./gateway";

async function getJson<T>(
  path: string,
  token: string | null,
): Promise<{ data: T | null; error: string | null }> {
  try {
    const response = await gatewayFetch(path, { token });
    const body = await response.json().catch(() => null);
    if (!response.ok)
      return {
        data: null,
        error: errorDetail(body, `${path} failed (${response.status}).`),
      };
    return { data: body as T, error: null };
  } catch (e) {
    return { data: null, error: (e as Error).message };
  }
}

export async function loadCatalog(
  token: string | null,
  parts: { metrics?: boolean } = {},
) {
  const [capabilities, metrics, datasets] = await Promise.all([
    getJson<CapabilitiesResponse>("/v1/capabilities", token),
    parts.metrics === false
      ? Promise.resolve({ data: null, error: null })
      : getJson<MetricsCatalog>("/v1/metrics", token),
    getJson<DatasetInfo[]>("/v1/datasets", token),
  ]);
  return {
    capabilities: capabilities.data,
    metrics: metrics.data,
    datasets: datasets.data ?? [],
    catalogErrors: [capabilities.error, metrics.error].filter(
      (e): e is string => Boolean(e),
    ),
  };
}
