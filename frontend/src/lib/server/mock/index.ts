/**
 * In-process mock of the gateway (`MOCK_API=1`). It speaks the same HTTP contract as the real `api`
 * service (`dev/contracts/api.openapi.json`) plus the assumed endpoints listed in docs/api-gaps.md, so
 * the BFF code path is identical in mock and real mode.
 *
 * Demo accounts: admin/admin (admin), user/user (authorized), pending/pending (not yet authorized).
 */
import type {
  Credentials,
  EvaluationReport,
  EvaluationRequest,
  FeedbackCreate,
  GenerationRequest,
  GenerationSave,
  GenerationSummary,
  ItemSummary,
  MetricId,
  PasswordChange,
  SearchQuery,
  SearchRequest,
  SessionInfo,
  UserUpdate,
} from "$lib/api/schema";
import { json } from "../gateway";
import {
  capabilities,
  datasets,
  items,
  metricsCatalog,
  mockState,
  newId,
  publicUser,
  type MockUser,
} from "./data";
import { evaluate, evaluateMetric } from "./evaluate";
import { generationStream, prepareGeneration, suggestName } from "./generate";
import { search } from "./search";

type Ctx = {
  request: Request;
  url: URL;
  params: string[];
  user: MockUser | null;
  token: string | null;
};
type Handler = (ctx: Ctx) => Response | Promise<Response>;

const routes: [string, RegExp, Handler][] = [];
function route(method: string, pattern: string, handler: Handler) {
  const re = new RegExp("^" + pattern.replace(/\{[^}]+\}/g, "([^/]+)") + "/?$");
  routes.push([method, re, handler]);
}

const notFound = () => json({ detail: "Not Found" }, 404);
const unauthorized = () => json({ detail: "Not authenticated" }, 401);
const forbidden = (detail = "Forbidden") => json({ detail }, 403);
const noContent = () => new Response(null, { status: 204 });

async function body<T>(ctx: Ctx): Promise<T> {
  try {
    return (await ctx.request.json()) as T;
  } catch {
    return {} as T;
  }
}

function session(user: MockUser | null): SessionInfo {
  return {
    user: user ? publicUser(user) : null,
    can_save: Boolean(user?.is_authorized),
  };
}

function requireSaver(ctx: Ctx): Response | null {
  if (!ctx.user) return unauthorized();
  if (!ctx.user.is_authorized)
    return forbidden(
      "Your account is waiting for authorization by an administrator.",
    );
  return null;
}

function requireAdmin(ctx: Ctx): Response | null {
  if (!ctx.user) return unauthorized();
  if (!ctx.user.is_admin) return forbidden();
  return null;
}

// --- health, catalog --------------------------------------------------------------------------
route("GET", "/health", () =>
  json({ status: "ok", service: "api (mock)", version: "mock" }),
);
route("GET", "/v1/capabilities", () => json(capabilities));
route("GET", "/v1/metrics", () => json(metricsCatalog));

// --- items (G1: list endpoints are not in the contract) -----------------------------------------
route("GET", "/v1/datasets", () => json(datasets));
route("GET", "/v1/items", ({ url }) => {
  const dataset = url.searchParams.get("dataset");
  const list: ItemSummary[] = items
    .filter((i) => !dataset || i.dataset === dataset)
    .map((i) => ({
      item_id: i.item_id,
      dataset: i.dataset,
      title: i.title,
      diagram_ids: i.diagrams.map((d) => d.diagram_id),
    }));
  return json(list);
});
route("GET", "/v1/items/{id}", ({ params }) => {
  const item = items.find((i) => i.item_id === decodeURIComponent(params[0]));
  return item ? json(item) : notFound();
});

// --- generation -------------------------------------------------------------------------------
route("POST", "/v1/generate", async (ctx) => {
  const request = await body<GenerationRequest>(ctx);
  const prepared = prepareGeneration(request);
  if (!prepared.ok) return json(prepared.body, prepared.status);
  if ((ctx.request.headers.get("accept") ?? "").includes("text/event-stream")) {
    return generationStream(prepared, ctx.request.signal);
  }
  return json(prepared.record);
});
route("POST", "/v1/generations/suggest-name", async (ctx) => {
  const { specification } = await body<{ specification: string }>(ctx);
  return json({ name: suggestName(specification ?? "") });
});
route("GET", "/v1/generations", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const state = mockState();
  const sort = ctx.url.searchParams.get("sort") ?? "date";
  const order = ctx.url.searchParams.get("order") ?? "desc";
  const list: GenerationSummary[] = [...state.saved.entries()]
    .filter(([, s]) => s.userId === ctx.user!.id)
    .map(([id, s]) => {
      const record = state.records.get(s.recordId);
      return {
        id,
        name: s.name,
        created_at: s.createdAt,
        model: record?.config.model.model ?? "",
        source_item_id: record?.config.source_item_id ?? null,
      };
    })
    .sort((a, b) => {
      const cmp =
        sort === "title"
          ? a.name.localeCompare(b.name)
          : a.created_at.localeCompare(b.created_at);
      return order === "asc" ? cmp : -cmp;
    });
  return json(list);
});
route("POST", "/v1/generations", async (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const payload = await body<GenerationSave>(ctx);
  const state = mockState();
  let record = payload.record_id
    ? state.records.get(payload.record_id)
    : undefined;
  if (!record && payload.record) {
    record = { ...payload.record, id: payload.record.id ?? newId("g") };
    state.records.set(record.id!, record);
  }
  if (!record) return json({ detail: "Unknown generation record." }, 422);
  if (!payload.name?.trim())
    return json({ detail: "A name is required." }, 422);
  const createdAt = new Date().toISOString();
  state.saved.set(record.id!, {
    userId: ctx.user!.id,
    name: payload.name.trim(),
    recordId: record.id!,
    createdAt,
  });
  const summary: GenerationSummary = {
    id: record.id!,
    name: payload.name.trim(),
    created_at: createdAt,
    model: record.config.model.model,
    source_item_id: record.config.source_item_id ?? null,
  };
  return json(summary, 201);
});
route("GET", "/v1/generations/{id}", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const state = mockState();
  const saved = state.saved.get(ctx.params[0]);
  if (!saved || saved.userId !== ctx.user!.id) return notFound();
  const record = state.records.get(saved.recordId);
  return record ? json(record) : notFound();
});
route("DELETE", "/v1/generations/{id}", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const state = mockState();
  const saved = state.saved.get(ctx.params[0]);
  if (!saved || saved.userId !== ctx.user!.id) return notFound();
  state.saved.delete(ctx.params[0]);
  return noContent();
});

// --- evaluation -------------------------------------------------------------------------------
route("POST", "/v1/evaluate", async (ctx) => {
  const request = await body<EvaluationRequest>(ctx);
  if (!request.candidate?.trim())
    return json(
      {
        detail: [
          {
            loc: ["body", "candidate"],
            msg: "Field required",
            type: "missing",
          },
        ],
      },
      422,
    );
  await new Promise((r) => setTimeout(r, 600));
  const report = evaluate(request);
  mockState().evaluations.set(report.id!, report);
  return json(report);
});
route("POST", "/v1/evaluate/{metric}", async (ctx) => {
  const request = await body<EvaluationRequest>(ctx);
  const metric = ctx.params[0] as MetricId;
  if (!metricsCatalog.metrics.some((m) => m.id === metric)) return notFound();
  return json(evaluateMetric(metric, request));
});
route("GET", "/v1/evaluations", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  return json(
    [...mockState().evaluations.values()].filter(
      (e) => e.user_id === ctx.user!.id,
    ),
  );
});
route("POST", "/v1/evaluations", async (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const report = await body<EvaluationReport>(ctx);
  const saved = {
    ...report,
    id: report.id ?? newId("e"),
    user_id: ctx.user!.id,
  };
  mockState().evaluations.set(saved.id, saved);
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { user_id, ...rest } = saved;
  return json(rest, 201);
});
route("GET", "/v1/evaluations/{id}", (ctx) => {
  const report = mockState().evaluations.get(ctx.params[0]);
  return report && report.user_id === ctx.user?.id ? json(report) : notFound();
});

// --- search -----------------------------------------------------------------------------------
function searchResponse(request: SearchRequest) {
  if (!request.query?.trim()) return json({ detail: "Empty query." }, 422);
  const result = search(request);
  return "error" in result ? json({ detail: result.error }, 422) : json(result);
}
route("POST", "/v1/search", async (ctx) =>
  searchResponse(await body<SearchRequest>(ctx)),
);
for (const target of ["specifications", "diagrams"] as const) {
  for (const queryType of ["text", "diagram"] as const) {
    route("POST", `/v1/search/${target}/from-${queryType}`, async (ctx) =>
      searchResponse({
        ...(await body<SearchQuery>(ctx)),
        target,
        query_type: queryType,
      }),
    );
  }
}

// --- feedback ---------------------------------------------------------------------------------
route("POST", "/v1/feedback", async (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const payload = await body<FeedbackCreate>(ctx);
  if (!payload.target_id || !["up", "down"].includes(payload.rating))
    return json({ detail: "target_id and rating are required." }, 422);
  const feedback = {
    ...payload,
    id: newId("f"),
    user_id: ctx.user!.id,
    created_at: new Date().toISOString(),
  };
  mockState().feedback.push(feedback);
  return json(feedback, 201);
});

// --- auth -------------------------------------------------------------------------------------
route("POST", "/v1/auth/login", async (ctx) => {
  const { username, password } = await body<Credentials>(ctx);
  const state = mockState();
  const user = state.users.find((u) => u.username === username);
  if (!user || user.password !== password)
    return json({ detail: "Invalid username or password." }, 401);
  user.last_login = new Date().toISOString();
  const token = crypto.randomUUID();
  state.sessions.set(token, user.id);
  // G3: the contract's SessionInfo has no token; the mock returns it as `token` (see session.ts).
  return json({ ...session(user), token });
});
route("POST", "/v1/auth/register", async (ctx) => {
  const { username, password } = await body<Credentials>(ctx);
  const state = mockState();
  if (!username?.trim() || !password || password.length < 4)
    return json(
      {
        detail:
          "Username and a password of at least 4 characters are required.",
      },
      422,
    );
  if (state.users.some((u) => u.username === username.trim()))
    return json({ detail: "This username is taken." }, 409);
  const user: MockUser = {
    id: newId("u"),
    username: username.trim(),
    password,
    is_admin: false,
    is_authorized: false,
    created_at: new Date().toISOString(),
    last_login: null,
  };
  state.users.push(user);
  return json(publicUser(user), 201);
});
route("POST", "/v1/auth/logout", (ctx) => {
  if (ctx.token) mockState().sessions.delete(ctx.token);
  return noContent();
});
route("GET", "/v1/auth/me", (ctx) =>
  ctx.token && !ctx.user ? unauthorized() : json(session(ctx.user)),
);
route("POST", "/v1/auth/password", async (ctx) => {
  if (!ctx.user) return unauthorized();
  const payload = await body<PasswordChange>(ctx);
  if (payload.current_password !== ctx.user.password)
    return json({ detail: "The current password is wrong." }, 422);
  if (!payload.new_password || payload.new_password.length < 4)
    return json(
      { detail: "The new password must have at least 4 characters." },
      422,
    );
  ctx.user.password = payload.new_password;
  return noContent();
});

// --- admin ------------------------------------------------------------------------------------
route(
  "GET",
  "/v1/admin/users",
  (ctx) => requireAdmin(ctx) ?? json(mockState().users.map(publicUser)),
);
route("PATCH", "/v1/admin/users/{id}", async (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const user = mockState().users.find((u) => u.id === ctx.params[0]);
  if (!user) return notFound();
  const update = await body<UserUpdate>(ctx);
  if (
    user.id === ctx.user!.id &&
    (update.is_admin === false || update.is_authorized === false)
  )
    return json(
      { detail: "You cannot revoke your own admin rights or authorization." },
      422,
    );
  if (update.is_authorized != null) user.is_authorized = update.is_authorized;
  if (update.is_admin != null) user.is_admin = update.is_admin;
  return json(publicUser(user));
});
route("DELETE", "/v1/admin/users/{id}", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const state = mockState();
  if (ctx.params[0] === ctx.user!.id)
    return json({ detail: "You cannot delete yourself." }, 422);
  const index = state.users.findIndex((u) => u.id === ctx.params[0]);
  if (index < 0) return notFound();
  state.users.splice(index, 1);
  for (const [token, userId] of state.sessions)
    if (userId === ctx.params[0]) state.sessions.delete(token);
  return noContent();
});
route("POST", "/v1/admin/users/{id}/password", async (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const user = mockState().users.find((u) => u.id === ctx.params[0]);
  if (!user) return notFound();
  const payload = await body<PasswordChange>(ctx);
  if (!payload.new_password || payload.new_password.length < 4)
    return json(
      { detail: "The new password must have at least 4 characters." },
      422,
    );
  user.password = payload.new_password;
  return noContent();
});

export async function handleMock(request: Request): Promise<Response> {
  const url = new URL(request.url);
  const auth = request.headers.get("authorization");
  const token = auth?.toLowerCase().startsWith("bearer ")
    ? auth.slice(7)
    : null;
  const state = mockState();
  const userId = token ? state.sessions.get(token) : undefined;
  const user = state.users.find((u) => u.id === userId) ?? null;
  for (const [method, re, handler] of routes) {
    if (method !== request.method) continue;
    const match = re.exec(url.pathname);
    if (match) {
      return handler({ request, url, params: match.slice(1), user, token });
    }
  }
  return notFound();
}
