import { error, redirect } from "@sveltejs/kit";
import type { PageServerLoad } from "./$types";
import type { EvaluationSummary, GenerationSummary } from "$lib/api/schema";
import { errorDetail } from "$lib/api/errors";
import { gatewayFetch } from "$lib/server/gateway";

/** D6: the page-size select offers these; anything else falls back to 20. */
const PAGE_SIZES = [10, 20, 50];

export const load: PageServerLoad = async ({
  locals,
  url,
  getClientAddress,
}) => {
  if (!locals.session.user) redirect(303, "/generate?login=1");
  const sort = url.searchParams.get("sort") === "title" ? "title" : "date";
  const order = url.searchParams.get("order") === "asc" ? "asc" : "desc";
  const page = Math.max(1, Number(url.searchParams.get("page")) || 1);
  const sizeParam = Number(url.searchParams.get("size"));
  const size = PAGE_SIZES.includes(sizeParam) ? sizeParam : 20;
  // D6: the evaluations table paginates on its own param, sharing the size.
  const evPage = Math.max(1, Number(url.searchParams.get("evPage")) || 1);
  if (!locals.session.can_save) {
    return {
      pending: true,
      items: [] as GenerationSummary[],
      total: 0,
      sort,
      order,
      page,
      size,
      evaluations: [] as EvaluationSummary[],
      evaluationsTotal: 0,
      evPage,
    };
  }
  const query = new URLSearchParams({
    sort,
    order,
    page: String(page),
    page_size: String(size),
  });
  const [response, evaluationsResponse] = await Promise.all([
    gatewayFetch(`/v1/generations?${query}`, {
      token: locals.token,
      clientAddress: getClientAddress(),
    }),
    // Saved evaluations had no listing anywhere before: the Data page shows them
    // next to the generations (D6: paginated like the generations, newest first).
    gatewayFetch(`/v1/evaluations?page=${evPage}&page_size=${size}`, {
      token: locals.token,
      clientAddress: getClientAddress(),
    }),
  ]);
  const body = await response.json().catch(() => null);
  if (!response.ok)
    error(response.status, errorDetail(body, "Could not load your data."));
  const items = body as GenerationSummary[];
  const total = Number(response.headers.get("x-total-count") ?? items.length);
  const evaluationsBody = await evaluationsResponse.json().catch(() => null);
  if (!evaluationsResponse.ok)
    error(
      evaluationsResponse.status,
      errorDetail(evaluationsBody, "Could not load your evaluations."),
    );
  const evaluations = evaluationsBody as EvaluationSummary[];
  const evaluationsTotal = Number(
    evaluationsResponse.headers.get("x-total-count") ?? evaluations.length,
  );
  return {
    pending: false,
    items,
    total,
    sort,
    order,
    page,
    size,
    evaluations,
    evaluationsTotal,
    evPage,
  };
};
