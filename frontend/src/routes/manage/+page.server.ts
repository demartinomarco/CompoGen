import { error, fail, redirect } from "@sveltejs/kit";
import type { Actions, PageServerLoad, RequestEvent } from "./$types";
import type { AdminModelsResponse, UserPublic } from "$lib/api/schema";
import { errorDetail } from "$lib/api/errors";
import { gatewayFetch } from "$lib/server/gateway";

function guard(locals: App.Locals) {
  if (!locals.session.user) redirect(303, "/generate?login=1");
  if (!locals.session.user.is_admin || !locals.session.user.is_authorized)
    error(403, "Administrators only.");
}

// D11: the Feedback tab is gone for good — rated content lives on /data now
// (the admin tables, D8–D10). The GET /v1/admin/feedback endpoint stays; D10
// consumes it with ?target_type=search.
export const load: PageServerLoad = async ({ locals, getClientAddress }) => {
  guard(locals);
  const usersResponse = await gatewayFetch("/v1/admin/users", {
    token: locals.token,
    clientAddress: getClientAddress(),
  });
  const users = await usersResponse.json().catch(() => null);
  if (!usersResponse.ok)
    error(
      usersResponse.status,
      errorDetail(users, "Could not load the users."),
    );
  // The model catalog (C23) loads gracefully: a broken catalog file must not
  // take the user management down with it — the tab shows the error instead.
  const modelsResponse = await gatewayFetch("/v1/admin/models", {
    token: locals.token,
    clientAddress: getClientAddress(),
  }).catch(() => null);
  let models: AdminModelsResponse | null = null;
  let modelsError: string | null = null;
  if (modelsResponse?.ok) {
    models = (await modelsResponse
      .json()
      .catch(() => null)) as AdminModelsResponse | null;
    if (!models) modelsError = "Could not read the model catalog.";
  } else {
    modelsError = errorDetail(
      await modelsResponse?.json().catch(() => null),
      "Could not load the model catalog.",
    );
  }
  return {
    users: users as UserPublic[],
    models,
    modelsError,
    me: locals.session.user!.id,
  };
};

async function call(
  event: RequestEvent,
  path: string,
  method: string,
  body?: unknown,
  success = "Done.",
) {
  guard(event.locals);
  const response = await gatewayFetch(path, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    token: event.locals.token,
    clientAddress: event.getClientAddress(),
  });
  if (!response.ok) {
    const detail = errorDetail(
      await response.json().catch(() => null),
      `Failed (${response.status}).`,
    );
    return fail(response.status, { error: detail });
  }
  return { message: success };
}

async function userId(event: RequestEvent) {
  const form = await event.request.formData();
  return { form, id: encodeURIComponent(String(form.get("id") ?? "")) };
}

export const actions: Actions = {
  authorize: async (event) => {
    const { id } = await userId(event);
    return call(
      event,
      `/v1/admin/users/${id}`,
      "PATCH",
      { is_authorized: true },
      "User authorized.",
    );
  },
  revoke: async (event) => {
    const { id } = await userId(event);
    return call(
      event,
      `/v1/admin/users/${id}`,
      "PATCH",
      { is_authorized: false },
      "Authorization revoked.",
    );
  },
  makeAdmin: async (event) => {
    const { id } = await userId(event);
    return call(
      event,
      `/v1/admin/users/${id}`,
      "PATCH",
      { is_admin: true },
      "User is now an admin.",
    );
  },
  unmakeAdmin: async (event) => {
    const { id } = await userId(event);
    return call(
      event,
      `/v1/admin/users/${id}`,
      "PATCH",
      { is_admin: false },
      "Admin rights removed.",
    );
  },
  password: async (event) => {
    const { form, id } = await userId(event);
    const password = String(form.get("password") ?? "");
    if (!password) return fail(422, { error: "Enter a new password." });
    return call(
      event,
      `/v1/admin/users/${id}/password`,
      "POST",
      { new_password: password },
      "Password changed.",
    );
  },
  delete: async (event) => {
    const { id } = await userId(event);
    return call(
      event,
      `/v1/admin/users/${id}`,
      "DELETE",
      undefined,
      "User deleted.",
    );
  },

  // --- models (C23/C24) --------------------------------------------------------------------------------

  /** The quick visibility switch on the models table: sends only ``visible``. */
  modelVisibility: async (event) => {
    const form = await event.request.formData();
    const model = String(form.get("model") ?? "");
    const visible = form.get("visible") === "true";
    if (!model) return fail(422, { error: "Missing model id." });
    return call(
      event,
      `/v1/admin/models/${encodeURIComponent(model)}`,
      "PATCH",
      { visible },
      visible
        ? "Model is offered to users again."
        : "Model hidden from the user-facing pickers.",
    );
  },

  /** The edit dialog: sends every editable field (unset keys would keep their value). */
  modelUpdate: async (event) => {
    const form = await event.request.formData();
    const model = String(form.get("model") ?? "");
    if (!model) return fail(422, { error: "Missing model id." });
    const text = (name: string) => {
      const value = String(form.get(name) ?? "").trim();
      return value === "" ? null : value;
    };
    const contextRaw = String(form.get("context_size") ?? "").trim();
    const context = contextRaw === "" ? null : Number(contextRaw);
    if (context !== null && (!Number.isInteger(context) || context < 1))
      return fail(422, { error: "Context size must be a positive number." });
    const update: Record<string, unknown> = {
      display_name: text("display_name"),
      name: text("name"),
      group: text("group"),
      quantization: text("quantization"),
      context_size: context,
      notes: text("notes"),
      // The dialog mirrors every checkbox with a hidden input ("true"/"false"),
      // so each flag is an explicit value — not "keep" (the dialog shows all).
      supports_system_prompt: form.get("supports_system_prompt") === "true",
      supports_thinking: form.get("supports_thinking") === "true",
      supports_tools: form.get("supports_tools") === "true",
      supports_gcd: form.get("supports_gcd") === "true",
    };
    const formats = form.getAll("prompt_formats").map(String);
    // The edit dialog shows the format checkboxes for generation models (sentinel);
    // an empty selection is then an explicit "none" — the backend rejects it with a
    // 422 — while embedding models (no sentinel) keep their current formats.
    if (form.get("has_formats") === "true") update.prompt_formats = formats;
    return call(
      event,
      `/v1/admin/models/${encodeURIComponent(model)}`,
      "PATCH",
      update,
      "Model updated.",
    );
  },

  /** Starts the capability check; returns the run state so the UI can poll it. */
  modelProbe: async (event) => {
    const form = await event.request.formData();
    const all = form.get("all") === "true";
    guard(event.locals);
    const response = await gatewayFetch("/v1/admin/models/probe", {
      method: "POST",
      body: JSON.stringify(all ? { all: true } : {}),
      token: event.locals.token,
      clientAddress: event.getClientAddress(),
    });
    const status = await response.json().catch(() => null);
    if (!response.ok)
      return fail(response.status, {
        error: errorDetail(status, `Failed (${response.status}).`),
      });
    return { message: "Capability check started.", probe: status };
  },
};
