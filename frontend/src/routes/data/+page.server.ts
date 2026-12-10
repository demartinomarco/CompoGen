import { error, redirect } from "@sveltejs/kit";
import type { PageServerLoad } from "./$types";
import type {
  AdminEvaluationSummary,
  AdminGenerationSummary,
  EvaluationSummary,
  Feedback,
  GenerationSummary,
  UserPublic,
} from "$lib/api/schema";
import type { SearchFeedbackRow } from "$lib/data/open";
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
  // D10: the admin's rated-searches table paginates on its own param too.
  const searchPage = Math.max(
    1,
    Number(url.searchParams.get("searchPage")) || 1,
  );
  // D8: admins see the union of everyone's saved generations (plus rated but
  // unsaved feedback rows) instead of their own list.
  const isAdmin = Boolean(locals.session.user.is_admin);
  if (!locals.session.can_save) {
    return {
      pending: true,
      isAdmin,
      items: [] as GenerationSummary[],
      total: 0,
      sort,
      order,
      page,
      size,
      evaluations: [] as EvaluationSummary[],
      evaluationsTotal: 0,
      evPage,
      adminItems: null as AdminGenerationSummary[] | null,
      adminTotal: 0,
      adminEvaluations: null as AdminEvaluationSummary[] | null,
      adminEvaluationsTotal: 0,
      searchFeedback: null as SearchFeedbackRow[] | null,
      searchFeedbackTotal: 0,
      searchPage,
    };
  }
  const init = { token: locals.token, clientAddress: getClientAddress() };
  if (isAdmin) {
    // D8/D9: the admin's union tables — everyone's saved items plus rated but
    // unsaved feedback rows, both paginated (generations on `page`,
    // evaluations on `evPage`, one shared size).
    const adminQuery = new URLSearchParams({
      page: String(page),
      page_size: String(size),
    });
    const evAdminQuery = new URLSearchParams({
      page: String(evPage),
      page_size: String(size),
    });
    const [adminResponse, evAdminResponse, feedbackResponse, usersResponse] =
      await Promise.all([
        gatewayFetch(`/v1/admin/generations?${adminQuery}`, init),
        gatewayFetch(`/v1/admin/evaluations?${evAdminQuery}`, init),
        // D10: rated searches exist only as feedback rows (search has no saved
        // items); the username is not part of the row, so join /v1/admin/users.
        gatewayFetch(
          `/v1/admin/feedback?target_type=search&page=${searchPage}&page_size=${size}`,
          init,
        ),
        gatewayFetch("/v1/admin/users", init),
      ]);
    const adminBody = await adminResponse.json().catch(() => null);
    if (!adminResponse.ok)
      error(
        adminResponse.status,
        errorDetail(adminBody, "Could not load the saved generations."),
      );
    const adminItems = adminBody as AdminGenerationSummary[];
    const adminTotal = Number(
      adminResponse.headers.get("x-total-count") ?? adminItems.length,
    );
    const evAdminBody = await evAdminResponse.json().catch(() => null);
    if (!evAdminResponse.ok)
      error(
        evAdminResponse.status,
        errorDetail(evAdminBody, "Could not load the saved evaluations."),
      );
    const adminEvaluations = evAdminBody as AdminEvaluationSummary[];
    const adminEvaluationsTotal = Number(
      evAdminResponse.headers.get("x-total-count") ?? adminEvaluations.length,
    );
    // The search table is auxiliary: a failing export degrades to an empty
    // table (like the /manage feedback load) instead of breaking the page.
    const feedbackBody = feedbackResponse.ok
      ? ((await feedbackResponse.json().catch(() => [])) as Feedback[])
      : [];
    const usersBody = usersResponse.ok
      ? ((await usersResponse.json().catch(() => [])) as UserPublic[])
      : [];
    const usernameById = new Map(usersBody.map((u) => [u.id, u.username]));
    const searchFeedback: SearchFeedbackRow[] = feedbackBody.map((f) => ({
      ...f,
      username: usernameById.get(f.user_id) ?? "?",
    }));
    const searchFeedbackTotal = feedbackResponse.ok
      ? Number(
          feedbackResponse.headers.get("x-total-count") ??
            searchFeedback.length,
        )
      : 0;
    return {
      pending: false,
      isAdmin: true,
      items: [] as GenerationSummary[],
      total: 0,
      sort,
      order,
      page,
      size,
      evaluations: [] as EvaluationSummary[],
      evaluationsTotal: 0,
      evPage,
      adminItems,
      adminTotal,
      adminEvaluations,
      adminEvaluationsTotal,
      searchFeedback,
      searchFeedbackTotal,
      searchPage,
    };
  }
  const query = new URLSearchParams({
    sort,
    order,
    page: String(page),
    page_size: String(size),
  });
  const [response, evaluationsResponse] = await Promise.all([
    gatewayFetch(`/v1/generations?${query}`, init),
    // Saved evaluations had no listing anywhere before: the Data page shows them
    // next to the generations (D6: paginated like the generations, newest first).
    gatewayFetch(`/v1/evaluations?page=${evPage}&page_size=${size}`, init),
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
    isAdmin: false,
    items,
    total,
    sort,
    order,
    page,
    size,
    evaluations,
    evaluationsTotal,
    evPage,
    adminItems: null as AdminGenerationSummary[] | null,
    adminTotal: 0,
    adminEvaluations: null as AdminEvaluationSummary[] | null,
    adminEvaluationsTotal: 0,
    searchFeedback: null as SearchFeedbackRow[] | null,
    searchFeedbackTotal: 0,
    searchPage,
  };
};
