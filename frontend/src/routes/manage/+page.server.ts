import { error, fail, redirect } from "@sveltejs/kit";
import type { Actions, PageServerLoad, RequestEvent } from "./$types";
import type { UserPublic } from "$lib/api/schema";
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
  return {
    users: users as UserPublic[],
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
};
