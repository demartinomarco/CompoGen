import { error, redirect } from "@sveltejs/kit";
import type { PageServerLoad } from "./$types";
import type { GenerationSummary } from "$lib/api/schema";
import { errorDetail } from "$lib/api/errors";
import { gatewayFetch } from "$lib/server/gateway";

const PAGE_SIZE = 20;

export const load: PageServerLoad = async ({
  locals,
  url,
  getClientAddress,
}) => {
  if (!locals.session.user) redirect(303, "/generate?login=1");
  const sort = url.searchParams.get("sort") === "title" ? "title" : "date";
  const order = url.searchParams.get("order") === "asc" ? "asc" : "desc";
  const page = Math.max(1, Number(url.searchParams.get("page")) || 1);
  if (!locals.session.can_save) {
    return {
      pending: true,
      items: [] as GenerationSummary[],
      total: 0,
      sort,
      order,
      page,
      pageSize: PAGE_SIZE,
    };
  }
  const query = new URLSearchParams({
    sort,
    order,
    page: String(page),
    page_size: String(PAGE_SIZE),
  });
  const response = await gatewayFetch(`/v1/generations?${query}`, {
    token: locals.token,
    clientAddress: getClientAddress(),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok)
    error(response.status, errorDetail(body, "Could not load your data."));
  const items = body as GenerationSummary[];
  const total = Number(response.headers.get("x-total-count") ?? items.length);
  return {
    pending: false,
    items,
    total,
    sort,
    order,
    page,
    pageSize: PAGE_SIZE,
  };
};
