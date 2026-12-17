/**
 * In-process mock of the gateway (`MOCK_API=1`). It follows the M5 gateway contract
 * (`backend/docs/m5_gateway.md`, `GET /openapi.json` of `services/api`) so the BFF code path is
 * identical in mock and real mode.
 *
 * Demo accounts: admin/admin (admin), user/user (authorized), pending/pending (not yet authorized).
 */
import type {
  AdminEvaluationSummary,
  AdminGenerationSummary,
  Credentials,
  EvaluationRequest,
  EvaluationSave,
  EvaluationSummary,
  Feedback,
  FeedbackCreate,
  GenerationRecord,
  GenerationRequest,
  GenerationSave,
  GenerationSummary,
  LoginResponse,
  MetricId,
  ModelUpdate,
  PasswordChange,
  ProbeResultInfo,
  ProbeRunStatus,
  SavedEvaluation,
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
import { evaluate, evaluateMetric, evaluationStream } from "./evaluate";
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
const conflict = (detail: string) => json({ detail }, 409);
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

/** Anonymous → 401, pending/revoked → 403 (M5 authorization matrix). */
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
  if (!ctx.user.is_admin || !ctx.user.is_authorized) return forbidden();
  return null;
}

function paginate<T>(list: T[], url: URL): Response {
  const page = Math.max(1, Number(url.searchParams.get("page") ?? 1) || 1);
  const size = Math.max(
    1,
    Math.min(200, Number(url.searchParams.get("page_size") ?? 50) || 50),
  );
  return json(list.slice((page - 1) * size, page * size), 200, {
    "x-total-count": String(list.length),
  });
}

function effectiveAdmins(): MockUser[] {
  return mockState().users.filter((u) => u.is_admin && u.is_authorized);
}

// --- health, catalog --------------------------------------------------------------------------
route("GET", "/health", () =>
  json({ status: "ok", service: "api (mock)", version: "mock" }),
);
// C23: the user plane serves the visible models only (mirrors the gateway's user_facing);
// the admin plane (GET /v1/admin/models) lists everything.
const visibleModels = () =>
  capabilities.models.filter((m) => m.visible !== false);
route("GET", "/v1/capabilities", () =>
  json({ ...capabilities, models: visibleModels() }),
);
route("GET", "/v1/models", ({ url }) => {
  const role = url.searchParams.get("role");
  return json(
    visibleModels().filter((m) =>
      role === "embedding" ? m.embedding : role ? !m.embedding : true,
    ),
  );
});
route("GET", "/v1/metrics", () => json(metricsCatalog));
route("GET", "/v1/datasets", () => json(datasets));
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
for (const path of ["/v1/generations/suggest-name", "/v1/suggest-name"]) {
  route("POST", path, async (ctx) => {
    const { specification } = await body<{ specification: string }>(ctx);
    if (!specification?.trim())
      return json({ detail: "specification is required." }, 422);
    return json({ name: suggestName(specification) });
  });
}

function summary(id: string): GenerationSummary | null {
  const state = mockState();
  const saved = state.saved.get(id);
  if (!saved) return null;
  const record = state.records.get(saved.recordId);
  return {
    id,
    name: saved.name,
    created_at: saved.createdAt,
    model: record?.config.model.model ?? "",
    source_item_id: record?.config.source_item_id ?? null,
  };
}

/**
 * Re-points feedback that referenced an unsaved target (`oldId`, the client-side record/report id)
 * at the row just created for it, so a like given before saving is not orphaned. Mirrors the real
 * gateway (`gateway/data.py::_adopt_feedback`).
 */
function adoptFeedback(
  userId: string,
  targetType: "generation" | "evaluation",
  oldId: string,
  newId: string,
) {
  for (const f of mockState().feedback) {
    if (
      f.user_id === userId &&
      f.target_type === targetType &&
      f.target_id === oldId &&
      !f.linked
    ) {
      f.target_id = newId;
      f.linked = true;
    }
  }
}

route("GET", "/v1/generations", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const state = mockState();
  const sort = ctx.url.searchParams.get("sort") ?? "date";
  const order = ctx.url.searchParams.get("order") ?? "desc";
  const list = [...state.saved.entries()]
    .filter(([, s]) => s.userId === ctx.user!.id)
    .map(([id]) => summary(id)!)
    .sort((a, b) => {
      const cmp =
        sort === "title"
          ? a.name.localeCompare(b.name)
          : a.created_at.localeCompare(b.created_at);
      return order === "asc" ? cmp : -cmp;
    });
  return paginate(list, ctx.url);
});
route("POST", "/v1/generations", async (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const payload = await body<GenerationSave>(ctx);
  if (!payload.record)
    return json(
      { detail: "record is required (record_id is not supported)." },
      422,
    );
  if (!payload.name?.trim())
    return json({ detail: "A name is required." }, 422);
  const state = mockState();
  const id = newId("g");
  const record: GenerationRecord = { ...payload.record, id };
  state.records.set(id, record);
  state.saved.set(id, {
    userId: ctx.user!.id,
    name: payload.name.trim(),
    recordId: id,
    createdAt: new Date().toISOString(),
  });
  if (payload.record.id)
    adoptFeedback(ctx.user!.id, "generation", payload.record.id, id);
  return json(summary(id), 201);
});
function ownSaved(ctx: Ctx) {
  const saved = mockState().saved.get(ctx.params[0]);
  return saved && saved.userId === ctx.user!.id ? saved : null;
}
route("GET", "/v1/generations/{id}", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const saved = ownSaved(ctx);
  const record = saved && mockState().records.get(saved.recordId);
  return record ? json(record) : notFound();
});
route("PATCH", "/v1/generations/{id}", async (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const saved = ownSaved(ctx);
  if (!saved) return notFound();
  const { name } = await body<{ name: string }>(ctx);
  if (!name?.trim()) return json({ detail: "A name is required." }, 422);
  saved.name = name.trim();
  return json(summary(ctx.params[0]));
});
route("DELETE", "/v1/generations/{id}", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const state = mockState();
  const saved = ownSaved(ctx);
  if (!saved) return notFound();
  // Mirror the gateway's FK (ON DELETE SET NULL): feedback linked to the deleted row
  // becomes unsaved, its snapshot backfilled from the record — the like stays visible
  // in the admin union instead of vanishing with the saved row.
  const record = state.records.get(saved.recordId);
  for (const f of state.feedback) {
    if (
      f.user_id === saved.userId &&
      f.target_type === "generation" &&
      f.linked &&
      f.target_id === ctx.params[0]
    ) {
      f.linked = false;
      f.snapshot ??= record
        ? {
            id: record.id,
            config: record.config,
            diagram: record.diagram,
            best_effort: record.best_effort,
          }
        : null;
    }
  }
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
  if ((ctx.request.headers.get("accept") ?? "").includes("text/event-stream"))
    return evaluationStream(request, ctx.request.signal);
  await new Promise((r) => setTimeout(r, 600));
  return json(evaluate(request));
});
route("POST", "/v1/evaluate/{metric}", async (ctx) => {
  const request = await body<EvaluationRequest>(ctx);
  const metric = ctx.params[0] as MetricId;
  if (!metricsCatalog.metrics.some((m) => m.id === metric)) return notFound();
  return json(evaluateMetric(metric, request));
});

function evaluationSummary(e: SavedEvaluation): EvaluationSummary {
  const req = e.report.request;
  return {
    id: e.id,
    created_at: e.created_at,
    generation_id: e.generation_id ?? null,
    source_item_id: req.source_item_id ?? null,
    reference_item_id: req.reference?.item_id ?? null,
    reference_diagram_id: req.reference?.diagram_id ?? null,
    has_reference_text: Boolean(req.reference?.text),
    metrics: e.report.results.map((r) => r.metric),
    calibration_version: e.report.calibration_version ?? null,
  };
}
route("GET", "/v1/evaluations", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const generationId = ctx.url.searchParams.get("generation_id");
  const list = [...mockState().evaluations.values()]
    .filter(
      (e) =>
        e.user_id === ctx.user!.id &&
        (!generationId || e.generation_id === generationId),
    )
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .map(evaluationSummary);
  return paginate(list, ctx.url);
});
route("POST", "/v1/evaluations", async (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const payload = await body<EvaluationSave>(ctx);
  if (!payload.report) return json({ detail: "report is required." }, 422);
  if (payload.generation_id) {
    const saved = mockState().saved.get(payload.generation_id);
    if (!saved || saved.userId !== ctx.user!.id)
      return json({ detail: "Generation not found." }, 404);
  }
  const saved: SavedEvaluation = {
    id: newId("e"),
    created_at: new Date().toISOString(),
    generation_id: payload.generation_id ?? null,
    report: payload.report,
  };
  mockState().evaluations.set(saved.id, { ...saved, user_id: ctx.user!.id });
  if (payload.report.id && payload.report.id !== saved.id)
    adoptFeedback(ctx.user!.id, "evaluation", payload.report.id, saved.id);
  return json(saved, 201);
});
route("GET", "/v1/evaluations/{id}", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const e = mockState().evaluations.get(ctx.params[0]);
  if (!e || e.user_id !== ctx.user!.id) return notFound();
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { user_id, ...rest } = e;
  return json(rest);
});
route("DELETE", "/v1/evaluations/{id}", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const state = mockState();
  const e = state.evaluations.get(ctx.params[0]);
  if (!e || e.user_id !== ctx.user!.id) return notFound();
  // Mirror the gateway's FK (ON DELETE SET NULL): feedback linked to the deleted
  // row becomes unsaved, its snapshot backfilled with the full report — the like
  // stays visible in the admin union instead of vanishing with the saved row.
  for (const f of state.feedback) {
    if (
      f.user_id === e.user_id &&
      f.target_type === "evaluation" &&
      f.linked &&
      f.target_id === ctx.params[0]
    ) {
      f.linked = false;
      f.snapshot ??= {
        id: e.id,
        created_at: e.created_at,
        request: e.report.request,
        results: e.report.results,
        calibration_version: e.report.calibration_version,
        code_version: e.report.code_version,
      };
    }
  }
  state.evaluations.delete(ctx.params[0]);
  return noContent();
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
  const state = mockState();
  const linked =
    payload.target_type === "search"
      ? false
      : payload.target_type === "generation"
        ? state.saved.get(payload.target_id)?.userId === ctx.user!.id
        : state.evaluations.get(payload.target_id)?.user_id === ctx.user!.id;
  if (!linked && !payload.snapshot)
    return json({ detail: "Unknown target and no snapshot." }, 404);
  // One row per user and target (like the real gateway): re-sending feedback updates the
  // existing row instead of adding a duplicate.
  const existing = state.feedback.find(
    (f) =>
      f.user_id === ctx.user!.id &&
      f.target_type === payload.target_type &&
      f.target_id === payload.target_id,
  );
  const feedback: Feedback = {
    ...payload,
    snapshot: linked ? null : (payload.snapshot ?? existing?.snapshot ?? null),
    id: existing?.id ?? newId("f"),
    user_id: ctx.user!.id,
    created_at: existing?.created_at ?? new Date().toISOString(),
    linked,
  };
  if (existing) Object.assign(existing, feedback);
  else state.feedback.push(feedback);
  return json(feedback, 201);
});
route("DELETE", "/v1/feedback", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  const type = ctx.url.searchParams.get("target_type") ?? "";
  const id = ctx.url.searchParams.get("target_id") ?? "";
  const state = mockState();
  const i = state.feedback.findIndex(
    (f) =>
      f.user_id === ctx.user!.id &&
      f.target_type === type &&
      f.target_id === id,
  );
  if (i >= 0) state.feedback.splice(i, 1);
  return noContent();
});
route("GET", "/v1/feedback", (ctx) => {
  const denied = requireSaver(ctx);
  if (denied) return denied;
  return paginate(
    mockState().feedback.filter((f) => f.user_id === ctx.user!.id),
    ctx.url,
  );
});

// --- auth -------------------------------------------------------------------------------------
const USERNAME = /^[a-z0-9][a-z0-9_.-]{2,63}$/;

route("POST", "/v1/auth/login", async (ctx) => {
  const { username, password } = await body<Credentials>(ctx);
  const state = mockState();
  const user = state.users.find(
    (u) => u.username === (username ?? "").trim().toLowerCase(),
  );
  if (!user || user.password !== password)
    return json({ detail: "Invalid username or password." }, 401);
  user.last_login = new Date().toISOString();
  const token = crypto.randomUUID();
  state.sessions.set(token, user.id);
  const response: LoginResponse = {
    ...session(user),
    expires_at: new Date(Date.now() + 7 * 86_400_000).toISOString(),
    token,
  };
  return json(response);
});
route("POST", "/v1/auth/register", async (ctx) => {
  const { username, password } = await body<Credentials>(ctx);
  const state = mockState();
  const name = (username ?? "").trim().toLowerCase();
  if (!USERNAME.test(name))
    return json(
      {
        detail:
          "Usernames have 3–64 characters: letters, digits, '_', '.', '-' (starting with a letter or digit).",
      },
      422,
    );
  if (!password || password.length < 8)
    return json({ detail: "The password needs at least 8 characters." }, 422);
  if (state.users.some((u) => u.username === name))
    return conflict("This username is taken.");
  const user: MockUser = {
    id: newId("u"),
    username: name,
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
// Invalid/expired tokens are anonymous (user: null), as in the gateway.
route("GET", "/v1/auth/me", (ctx) => json(session(ctx.user)));
route("POST", "/v1/auth/password", async (ctx) => {
  if (!ctx.user) return unauthorized();
  const payload = await body<PasswordChange>(ctx);
  if (payload.current_password !== ctx.user.password)
    return forbidden("The current password is wrong.");
  if (!payload.new_password || payload.new_password.length < 8)
    return json(
      { detail: "The new password needs at least 8 characters." },
      422,
    );
  ctx.user.password = payload.new_password;
  return noContent();
});

// --- admin ------------------------------------------------------------------------------------
route("GET", "/v1/admin/users", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const users = [...mockState().users].sort(
    (a, b) =>
      Number(a.is_authorized) - Number(b.is_authorized) ||
      a.created_at.localeCompare(b.created_at),
  );
  return json(users.map(publicUser));
});
route("PATCH", "/v1/admin/users/{id}", async (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const user = mockState().users.find((u) => u.id === ctx.params[0]);
  if (!user) return notFound();
  const update = await body<UserUpdate>(ctx);
  if (update.is_admin === true && update.is_authorized === false)
    return json({ detail: "An admin must be authorized." }, 422);
  const demotes = update.is_admin === false || update.is_authorized === false;
  if (demotes && user.id === ctx.user!.id)
    return conflict(
      "You cannot revoke your own admin rights or authorization.",
    );
  if (
    demotes &&
    user.is_admin &&
    user.is_authorized &&
    effectiveAdmins().length <= 1
  )
    return conflict("The last admin cannot be removed.");
  if (update.is_authorized != null) user.is_authorized = update.is_authorized;
  if (update.is_admin != null) {
    user.is_admin = update.is_admin;
    if (update.is_admin) user.is_authorized = true;
  }
  return json(publicUser(user));
});
route("DELETE", "/v1/admin/users/{id}", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const state = mockState();
  if (ctx.params[0] === ctx.user!.id)
    return conflict("You cannot delete yourself.");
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
  const state = mockState();
  const user = state.users.find((u) => u.id === ctx.params[0]);
  if (!user) return notFound();
  const payload = await body<PasswordChange>(ctx);
  if (!payload.new_password || payload.new_password.length < 8)
    return json(
      { detail: "The new password needs at least 8 characters." },
      422,
    );
  user.password = payload.new_password;
  for (const [token, userId] of state.sessions)
    if (userId === user.id && token !== ctx.token) state.sessions.delete(token);
  return noContent();
});
route("GET", "/v1/admin/feedback", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  // D10: optional target_type filter, paginated like the backend export.
  const target = ctx.url.searchParams.get("target_type");
  const rows = mockState().feedback.filter(
    (f) => !target || f.target_type === target,
  );
  return paginate(rows, ctx.url);
});

// Everything saved **or rated**, across all users (D4): the union of the saved rows
// (with the owner's rating) and the generation feedback that is not linked to any
// saved row. Mirrors `gateway/data.py::list_admin_generations`.
route("GET", "/v1/admin/generations", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const state = mockState();
  const rows: AdminGenerationSummary[] = [];
  for (const [id, saved] of state.saved) {
    const owner = state.users.find((u) => u.id === saved.userId);
    const rating =
      state.feedback.find(
        (f) =>
          f.user_id === saved.userId &&
          f.target_type === "generation" &&
          f.linked &&
          f.target_id === id,
      )?.rating ?? null;
    rows.push({
      source: "saved",
      id,
      name: saved.name,
      created_at: saved.createdAt,
      model: summary(id)?.model || null,
      source_item_id: summary(id)?.source_item_id ?? null,
      user_id: saved.userId,
      username: owner?.username ?? "?",
      rating,
      snapshot: null,
    });
  }
  for (const f of state.feedback) {
    if (f.target_type !== "generation" || f.linked) continue;
    const owner = state.users.find((u) => u.id === f.user_id);
    rows.push({
      source: "feedback",
      id: f.id,
      name: null,
      created_at: f.created_at,
      model: null,
      source_item_id: null,
      user_id: f.user_id,
      username: owner?.username ?? "?",
      rating: f.rating,
      snapshot: f.snapshot,
    });
  }
  rows.sort((a, b) => b.created_at.localeCompare(a.created_at));
  return paginate(rows, ctx.url);
});

route("GET", "/v1/admin/generations/{id}", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const saved = mockState().saved.get(ctx.params[0]);
  const record = saved && mockState().records.get(saved.recordId);
  return record ? json(record) : notFound();
});

// Sibling of the admin generations union (D5), for evaluations: saved rows (with the
// owner's rating) plus evaluation feedback not linked to any saved row. Unsaved
// evaluation feedback carries the full report in its snapshot.
route("GET", "/v1/admin/evaluations", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const state = mockState();
  const rows: AdminEvaluationSummary[] = [];
  for (const [id, e] of state.evaluations) {
    const owner = state.users.find((u) => u.id === e.user_id);
    const rating =
      state.feedback.find(
        (f) =>
          f.user_id === e.user_id &&
          f.target_type === "evaluation" &&
          f.linked &&
          f.target_id === id,
      )?.rating ?? null;
    rows.push({
      ...evaluationSummary(e),
      source: "saved",
      user_id: e.user_id,
      username: owner?.username ?? "?",
      rating,
      snapshot: null,
    });
  }
  for (const f of state.feedback) {
    if (f.target_type !== "evaluation" || f.linked) continue;
    const owner = state.users.find((u) => u.id === f.user_id);
    const snap = (f.snapshot ?? {}) as {
      request?: EvaluationRequest;
      results?: Array<{ metric?: string }>;
      calibration_version?: string;
    };
    const reference = snap.request?.reference;
    rows.push({
      source: "feedback",
      id: f.id,
      created_at: f.created_at,
      generation_id: null,
      source_item_id: snap.request?.source_item_id ?? null,
      reference_item_id: reference?.item_id ?? null,
      reference_diagram_id: reference?.diagram_id ?? null,
      has_reference_text: Boolean(reference?.text),
      metrics: (snap.results ?? [])
        .map((r) => r.metric)
        .filter((m): m is string => Boolean(m)),
      calibration_version: snap.calibration_version ?? null,
      user_id: f.user_id,
      username: owner?.username ?? "?",
      rating: f.rating,
      snapshot: f.snapshot,
    });
  }
  rows.sort((a, b) => b.created_at.localeCompare(a.created_at));
  return paginate(rows, ctx.url);
});

route("GET", "/v1/admin/evaluations/{id}", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const e = mockState().evaluations.get(ctx.params[0]);
  if (!e) return notFound();
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { user_id, ...rest } = e;
  return json(rest);
});

// --- admin: model catalog (C23/C24) ----------------------------------------------------------------
// The admin plane lists the full catalog (hidden models included); updates mutate the in-memory
// models (the real gateway writes models.json). The capability check is simulated: a run "finishes"
// MOCK_PROBE_MS after it started and verifies its targets, mirroring the probe write-back.

const MOCK_PROBE_MS = 1500;

type MockProbeRun = {
  targets: string[];
  startedAt: number;
  finishedAt: number | null;
  finished: boolean;
  note: string | null;
  error: string | null;
  results: ProbeResultInfo[];
  skipped: [string, string][];
  excluded: string[];
  written: boolean;
};

let probeRun: MockProbeRun | null = null;

/** The models a run would check: the visible llama.cpp ones (the API hosts cost money). */
function probeTargets(all: boolean, models: string[] | null): string[] {
  if (models) return models;
  const active = capabilities.models.filter(
    (m) => m.visible !== false && m.model_host === "llamacpp",
  );
  return (all ? active : active.filter((m) => m.unverified)).map(
    (m) => m.model,
  );
}

/** The run state as the API serves it; finalizes a due run (verifying its targets) on the way. */
function probeApiState(): ProbeRunStatus | null {
  const run = probeRun;
  if (!run) return null;
  if (!run.finished && Date.now() - run.startedAt >= MOCK_PROBE_MS) {
    run.finished = true;
    run.finishedAt = Date.now();
    for (const id of run.targets) {
      const model = capabilities.models.find((m) => m.model === id);
      if (model) {
        model.unverified = false;
        run.results.push({ model: id, status: "verified", error: null });
      }
    }
    run.written = run.results.length > 0;
  }
  return {
    state: run.finished ? "finished" : "running",
    started_at: new Date(run.startedAt).toISOString(),
    finished_at: run.finishedAt ? new Date(run.finishedAt).toISOString() : null,
    note: run.note,
    error: run.error,
    results: run.results,
    skipped: run.skipped,
    excluded: run.excluded,
    written: run.written,
  };
}

route("GET", "/v1/admin/models", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  return json({
    models: capabilities.models,
    status: capabilities.catalog_status ?? null,
    probe: probeApiState(),
  });
});

route("POST", "/v1/admin/models/probe", async (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  if (probeApiState()?.state === "running")
    return conflict("A capability check is already running.");
  const payload = await body<{ all?: boolean; models?: string[] }>(ctx);
  const targets = probeTargets(Boolean(payload.all), payload.models ?? null);
  probeRun = {
    targets,
    startedAt: Date.now(),
    finishedAt: null,
    finished: false,
    note: targets.length
      ? null
      : payload.all
        ? "No active llama.cpp model to check."
        : "Nothing to check: every active model is verified.",
    error: null,
    results: [],
    skipped: [],
    excluded: [],
    written: false,
  };
  return json(probeApiState(), 202);
});

route("GET", "/v1/admin/models/probe", (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  const state = probeApiState();
  if (!state) return notFound();
  return json(state);
});

route("PATCH", "/v1/admin/models/{id}", async (ctx) => {
  const denied = requireAdmin(ctx);
  if (denied) return denied;
  if (probeApiState()?.state === "running")
    return conflict(
      "A capability check is running and rewrites the catalog file; wait for it to finish before editing models.",
    );
  const model = capabilities.models.find((m) => m.model === ctx.params[0]);
  if (!model) return notFound();
  const update = await body<ModelUpdate>(ctx);
  // Only the keys present in the request change; a null resets the nullable fields again
  // (the real gateway removes the overlay key; `group` is required and stays).
  if (update.visible != null) model.visible = update.visible;
  if ("display_name" in update)
    model.display_name = update.display_name ?? null;
  if (update.name) model.name = update.name;
  if (update.group) model.group = update.group;
  if (update.supports_system_prompt != null)
    model.supports_system_prompt = update.supports_system_prompt;
  if (update.supports_thinking != null)
    model.supports_thinking = update.supports_thinking;
  if (update.supports_tools != null)
    model.supports_tools = update.supports_tools;
  if (update.supports_gcd != null) model.supports_gcd = update.supports_gcd;
  if (update.prompt_formats != null) {
    if (!update.prompt_formats.length && !model.embedding)
      return json(
        { detail: "prompt_formats must not be empty for a generation model." },
        422,
      );
    model.prompt_formats = update.prompt_formats;
  }
  if ("context_size" in update)
    model.context_size = update.context_size ?? null;
  if ("notes" in update) model.notes = update.notes ?? null;
  if ("thinking_off_alias" in update)
    model.thinking_off_alias = update.thinking_off_alias ?? null;
  return json(model);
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
