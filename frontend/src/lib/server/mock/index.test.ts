/**
 * In-process mock gateway (`npm run dev` without API_URL): it must follow the
 * M5 gateway contract the BFF relies on — auth/session lifecycle, the
 * authorization matrix, saved generations, admin safeguards, the leak filter.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { defaultGenerationConfig } from "$lib/config/constraints";
import { handleMock } from "./index";
import { capabilities, items } from "./data";

const STATE_KEY = Symbol.for("compogen.mock.state");

function req(
  method: string,
  path: string,
  {
    token,
    body,
    accept,
  }: { token?: string; body?: unknown; accept?: string } = {},
) {
  const headers: Record<string, string> = {};
  if (token) headers.authorization = `Bearer ${token}`;
  if (body !== undefined) headers["content-type"] = "application/json";
  if (accept) headers.accept = accept;
  return handleMock(
    new Request(`http://mock.local${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  );
}

async function login(username: string, password = username) {
  const response = await req("POST", "/v1/auth/login", {
    body: { username, password },
  });
  expect(response.status).toBe(200);
  return (await response.json()).token as string;
}

/** Pristine catalog models: the admin routes (and the simulated probe) mutate them in place. */
const PRISTINE_MODELS = structuredClone(capabilities.models);

beforeEach(() => {
  delete (globalThis as Record<symbol, unknown>)[STATE_KEY];
  capabilities.models.forEach((model, index) =>
    Object.assign(model, structuredClone(PRISTINE_MODELS[index])),
  );
});

describe("mock gateway: catalog", () => {
  it("serves health, capabilities, datasets and items", async () => {
    expect((await req("GET", "/health")).status).toBe(200);
    const caps = await (await req("GET", "/v1/capabilities")).json();
    expect(caps.models.length).toBeGreaterThan(0);

    const datasets = await (await req("GET", "/v1/datasets")).json();
    const first = datasets[0].items[0];
    expect(first.base_diagram_ids.length).toBeGreaterThan(0);

    const item = await (
      await req("GET", `/v1/items/${encodeURIComponent(first.id)}`)
    ).json();
    expect(item.item_id).toBe(first.id);

    expect((await req("GET", "/v1/items/nope")).status).toBe(404);
  });

  it("filters models by role", async () => {
    const embedding = await (
      await req("GET", "/v1/models?role=embedding")
    ).json();
    const generation = await (
      await req("GET", "/v1/models?role=generation")
    ).json();
    expect(embedding.every((m: { embedding: boolean }) => m.embedding)).toBe(
      true,
    );
    expect(generation.some((m: { embedding: boolean }) => m.embedding)).toBe(
      false,
    );
  });

  it("unknown routes and wrong methods are 404", async () => {
    expect((await req("GET", "/v1/nope")).status).toBe(404);
    expect((await req("DELETE", "/v1/capabilities")).status).toBe(404);
  });
});

describe("mock gateway: auth", () => {
  it("login → me → logout", async () => {
    const response = await req("POST", "/v1/auth/login", {
      body: { username: " USER ", password: "user" },
    });
    const body = await response.json();
    expect(body.user.username).toBe("user");
    expect(body.user).not.toHaveProperty("password");
    expect(body.can_save).toBe(true);
    expect(Date.parse(body.expires_at)).toBeGreaterThan(Date.now());

    const me = await (
      await req("GET", "/v1/auth/me", { token: body.token })
    ).json();
    expect(me.user.username).toBe("user");

    expect(
      (await req("POST", "/v1/auth/logout", { token: body.token })).status,
    ).toBe(204);
    const after = await (
      await req("GET", "/v1/auth/me", { token: body.token })
    ).json();
    expect(after).toEqual({ user: null, can_save: false });
  });

  it("rejects wrong credentials", async () => {
    const response = await req("POST", "/v1/auth/login", {
      body: { username: "user", password: "nope" },
    });
    expect(response.status).toBe(401);
  });

  it("registers pending users and validates input", async () => {
    expect(
      (
        await req("POST", "/v1/auth/register", {
          body: { username: "x", password: "longenough" },
        })
      ).status,
    ).toBe(422);
    expect(
      (
        await req("POST", "/v1/auth/register", {
          body: { username: "newbie", password: "short" },
        })
      ).status,
    ).toBe(422);
    expect(
      (
        await req("POST", "/v1/auth/register", {
          body: { username: "user", password: "longenough" },
        })
      ).status,
    ).toBe(409);
    const created = await req("POST", "/v1/auth/register", {
      body: { username: "Newbie", password: "longenough" },
    });
    expect(created.status).toBe(201);
    expect((await created.json()).is_authorized).toBe(false);
    const token = await login("newbie", "longenough");
    const me = await (await req("GET", "/v1/auth/me", { token })).json();
    expect(me.can_save).toBe(false);
  });

  it("changes the password only with the current one", async () => {
    const token = await login("user");
    expect(
      (
        await req("POST", "/v1/auth/password", {
          token,
          body: { current_password: "x", new_password: "longenough" },
        })
      ).status,
    ).toBe(403);
    expect(
      (
        await req("POST", "/v1/auth/password", {
          token,
          body: { current_password: "user", new_password: "short" },
        })
      ).status,
    ).toBe(422);
    expect(
      (
        await req("POST", "/v1/auth/password", {
          token,
          body: { current_password: "user", new_password: "longenough" },
        })
      ).status,
    ).toBe(204);
    await login("user", "longenough");
    expect((await req("POST", "/v1/auth/password", { body: {} })).status).toBe(
      401,
    );
  });
});

describe("mock gateway: saved generations", () => {
  it("anonymous → 401, pending → 403", async () => {
    expect((await req("GET", "/v1/generations")).status).toBe(401);
    const pending = await login("pending");
    const response = await req("GET", "/v1/generations", { token: pending });
    expect(response.status).toBe(403);
    expect((await response.json()).detail).toMatch(/authorization/);
  });

  it("lists, paginates, renames and deletes the user's own generations", async () => {
    const token = await login("user");
    const list = await req("GET", "/v1/generations?page_size=1", { token });
    expect(list.headers.get("x-total-count")).toBe("2");
    const [first] = await list.json();
    expect(first.name).toBeTruthy();

    const renamed = await req("PATCH", `/v1/generations/${first.id}`, {
      token,
      body: { name: "  Renamed  " },
    });
    expect((await renamed.json()).name).toBe("Renamed");
    expect(
      (
        await req("PATCH", `/v1/generations/${first.id}`, {
          token,
          body: { name: " " },
        })
      ).status,
    ).toBe(422);

    // Other users cannot see it.
    const admin = await login("admin");
    expect(
      (await req("GET", `/v1/generations/${first.id}`, { token: admin }))
        .status,
    ).toBe(404);

    expect(
      (await req("DELETE", `/v1/generations/${first.id}`, { token })).status,
    ).toBe(204);
    expect(
      (await req("GET", `/v1/generations/${first.id}`, { token })).status,
    ).toBe(404);
  });

  it("saves a generation with a name", async () => {
    const token = await login("user");
    expect(
      (await req("POST", "/v1/generations", { token, body: { name: "x" } }))
        .status,
    ).toBe(422);
    const created = await req("POST", "/v1/generations", {
      token,
      body: { name: " Mine ", record: { config: { model: { model: "m" } } } },
    });
    expect(created.status).toBe(201);
    const summary = await created.json();
    expect(summary).toMatchObject({ name: "Mine", model: "m" });
    const record = await (
      await req("GET", `/v1/generations/${summary.id}`, { token })
    ).json();
    expect(record.id).toBe(summary.id);
  });
});

describe("mock gateway: generation", () => {
  const source = items[0];
  const body = () => ({
    specification: source.specification,
    source_item_id: source.item_id,
    exclude_item_ids: [],
    ...defaultGenerationConfig(capabilities),
  });

  it("rejects an empty specification", async () => {
    const response = await req("POST", "/v1/generate", {
      body: { ...body(), specification: "  " },
    });
    expect(response.status).toBe(422);
  });

  it("never uses the source item as an example (leak filter)", async () => {
    for (let i = 0; i < 5; i++) {
      const record = await (
        await req("POST", "/v1/generate", { body: body() })
      ).json();
      expect(record.excluded_item_ids).toContain(source.item_id);
      expect(record.diagram).toMatch(/@startuml/);
      for (const example of record.examples)
        expect(example.item_id).not.toBe(source.item_id);
    }
  });

  it("streams SSE when asked", async () => {
    const controller = new AbortController();
    const response = await handleMock(
      new Request("http://mock.local/v1/generate", {
        method: "POST",
        headers: {
          accept: "text/event-stream",
          "content-type": "application/json",
        },
        body: JSON.stringify(body()),
        signal: controller.signal,
      }),
    );
    expect(response.headers.get("content-type")).toContain("text/event-stream");
    controller.abort();
    await response.body?.cancel().catch(() => undefined);
  });

  it("suggests a name", async () => {
    const response = await req("POST", "/v1/generations/suggest-name", {
      body: { specification: source.specification },
    });
    expect((await response.json()).name).toBeTruthy();
    expect(
      (await req("POST", "/v1/suggest-name", { body: { specification: " " } }))
        .status,
    ).toBe(422);
  });
});

describe("mock gateway: search and feedback", () => {
  it("rejects empty queries and returns hits otherwise", async () => {
    expect(
      (
        await req("POST", "/v1/search", {
          body: { query: " ", target: "specifications", query_type: "text" },
        })
      ).status,
    ).toBe(422);
    const page = await (
      await req("POST", "/v1/search/specifications/from-text", {
        body: { query: items[0].title, page: 1, page_size: 5 },
      })
    ).json();
    expect(Array.isArray(page.hits)).toBe(true);
  });

  it("feedback needs a linked target or a snapshot", async () => {
    const token = await login("user");
    expect(
      (
        await req("POST", "/v1/feedback", {
          token,
          body: { target_type: "search", target_id: "s", rating: "meh" },
        })
      ).status,
    ).toBe(422);
    expect(
      (
        await req("POST", "/v1/feedback", {
          token,
          body: { target_type: "search", target_id: "s", rating: "up" },
        })
      ).status,
    ).toBe(404);
    const created = await req("POST", "/v1/feedback", {
      token,
      body: {
        target_type: "search",
        target_id: "s",
        rating: "up",
        snapshot: { q: 1 },
      },
    });
    expect(created.status).toBe(201);
    expect((await created.json()).linked).toBe(false);
    const linked = await req("POST", "/v1/feedback", {
      token,
      body: {
        target_type: "generation",
        target_id: "g-demo-1",
        rating: "down",
        snapshot: { x: 1 },
      },
    });
    const feedback = await linked.json();
    expect(feedback.linked).toBe(true);
    expect(feedback.snapshot).toBeNull();
    expect(
      (await (await req("GET", "/v1/feedback", { token })).json()).length,
    ).toBe(2);
  });

  it("deletes feedback (undo by re-click), idempotently", async () => {
    const token = await login("user");
    const created = await req("POST", "/v1/feedback", {
      token,
      body: {
        target_type: "search",
        target_id: "s-del",
        rating: "up",
        snapshot: { q: 1 },
      },
    });
    expect(created.status).toBe(201);
    const del = await req(
      "DELETE",
      "/v1/feedback?target_type=search&target_id=s-del",
      { token },
    );
    expect(del.status).toBe(204);
    const list = (await (
      await req("GET", "/v1/feedback", { token })
    ).json()) as Array<{ target_id: string }>;
    expect(list.some((f) => f.target_id === "s-del")).toBe(false);
    expect(
      (
        await req("DELETE", "/v1/feedback?target_type=search&target_id=s-del", {
          token,
        })
      ).status,
    ).toBe(204);
  });

  it("updates the row when feedback for the same target is sent again", async () => {
    const token = await login("user");
    const first = await req("POST", "/v1/feedback", {
      token,
      body: {
        target_type: "search",
        target_id: "s-dup",
        rating: "up",
        snapshot: { q: 1 },
      },
    });
    const second = await req("POST", "/v1/feedback", {
      token,
      body: {
        target_type: "search",
        target_id: "s-dup",
        rating: "down",
        snapshot: { q: 1 },
      },
    });
    expect(first.status).toBe(201);
    expect(second.status).toBe(201);
    expect((await second.json()).id).toBe((await first.json()).id);
    const rows = await (await req("GET", "/v1/feedback", { token })).json();
    expect(
      rows.filter((f: { target_id: string }) => f.target_id === "s-dup"),
    ).toHaveLength(1);
    expect(
      rows.find((f: { target_id: string }) => f.target_id === "s-dup").rating,
    ).toBe("down");
  });

  it("adopts pre-save feedback when a generation or evaluation is saved", async () => {
    const token = await login("user");
    // Like the unsaved record by its record id, then save it under a fresh row id.
    const liked = await (
      await req("POST", "/v1/feedback", {
        token,
        body: {
          target_type: "generation",
          target_id: "rec-like-1",
          rating: "up",
          snapshot: { diagram: "x" },
        },
      })
    ).json();
    expect(liked.linked).toBe(false);
    const saved = await req("POST", "/v1/generations", {
      token,
      body: {
        name: "liked",
        record: { id: "rec-like-1", config: { model: { model: "m" } } },
      },
    });
    expect(saved.status).toBe(201);
    const summary = await saved.json();
    const rows = await (await req("GET", "/v1/feedback", { token })).json();
    const adopted = rows.find((f: { id: string }) => f.id === liked.id);
    expect(adopted.target_id).toBe(summary.id);
    expect(adopted.linked).toBe(true);

    // Same for a like given before saving an evaluation report.
    const likedEval = await (
      await req("POST", "/v1/feedback", {
        token,
        body: {
          target_type: "evaluation",
          target_id: "e-rep-like",
          rating: "down",
          snapshot: { config: {} },
        },
      })
    ).json();
    expect(likedEval.linked).toBe(false);
    const savedEval = await req("POST", "/v1/evaluations", {
      token,
      body: {
        report: {
          id: "e-rep-like",
          request: { candidate: "@startuml\n[A] -- B\n@enduml" },
          results: [],
        },
      },
    });
    expect(savedEval.status).toBe(201);
    const savedEvalBody = await savedEval.json();
    const rows2 = await (await req("GET", "/v1/feedback", { token })).json();
    const adoptedEval = rows2.find(
      (f: { id: string }) => f.id === likedEval.id,
    );
    expect(adoptedEval.target_id).toBe(savedEvalBody.id);
    expect(adoptedEval.linked).toBe(true);
  });
});

describe("mock gateway: admin safeguards", () => {
  it("only admins list users", async () => {
    const user = await login("user");
    expect((await req("GET", "/v1/admin/users", { token: user })).status).toBe(
      403,
    );
    const admin = await login("admin");
    const users = await (
      await req("GET", "/v1/admin/users", { token: admin })
    ).json();
    // Pending users first.
    expect(users[0].is_authorized).toBe(false);
  });

  it("protects the last admin and the admin's own rights", async () => {
    const admin = await login("admin");
    expect(
      (
        await req("PATCH", "/v1/admin/users/u-admin", {
          token: admin,
          body: { is_admin: false },
        })
      ).status,
    ).toBe(409);
    expect(
      (await req("DELETE", "/v1/admin/users/u-admin", { token: admin })).status,
    ).toBe(409);
    expect(
      (
        await req("PATCH", "/v1/admin/users/u-user", {
          token: admin,
          body: { is_admin: true, is_authorized: false },
        })
      ).status,
    ).toBe(422);
  });

  it("promoting authorizes; deleting a user ends their sessions", async () => {
    const admin = await login("admin");
    const promoted = await (
      await req("PATCH", "/v1/admin/users/u-pending", {
        token: admin,
        body: { is_admin: true },
      })
    ).json();
    expect(promoted).toMatchObject({ is_admin: true, is_authorized: true });

    const user = await login("user");
    expect(
      (await req("DELETE", "/v1/admin/users/u-user", { token: admin })).status,
    ).toBe(204);
    const me = await (await req("GET", "/v1/auth/me", { token: user })).json();
    expect(me.user).toBeNull();
  });

  it("an admin password reset keeps only the admin's session", async () => {
    const admin = await login("admin");
    const user = await login("user");
    expect(
      (
        await req("POST", "/v1/admin/users/u-user/password", {
          token: admin,
          body: { new_password: "longenough" },
        })
      ).status,
    ).toBe(204);
    expect(
      (await (await req("GET", "/v1/auth/me", { token: user })).json()).user,
    ).toBeNull();
    expect(
      (await (await req("GET", "/v1/auth/me", { token: admin })).json()).user,
    ).not.toBeNull();
  });
});

describe("mock gateway: admin saved data (D4)", () => {
  async function saveGeneration(token: string, name: string, recId: string) {
    const response = await req("POST", "/v1/generations", {
      token,
      body: {
        name,
        record: {
          id: recId,
          config: { specification: `spec of ${name}`, model: { model: "m" } },
          diagram: "@startuml\n[A] -- B\n@enduml",
        },
      },
    });
    expect(response.status).toBe(201);
    return (await response.json()) as { id: string };
  }

  it("unions every user's saved generations with rated-but-unsaved feedback", async () => {
    const admin = await login("admin");
    const user = await login("user");
    // A second, later-authorized user proves the listing is cross-user.
    await req("POST", "/v1/auth/register", {
      body: { username: "carol", password: "longenough" },
    });
    const me = await req("GET", "/v1/admin/users", { token: admin });
    const carolId = (
      (await me.json()) as Array<{ id: string; username: string }>
    ).find((u) => u.username === "carol")!.id;
    await req("PATCH", `/v1/admin/users/${carolId}`, {
      token: admin,
      body: { is_authorized: true },
    });
    const carol = await login("carol", "longenough");

    const rated = await saveGeneration(user, "rated", "rec-rated");
    await req("POST", "/v1/feedback", {
      token: user,
      body: {
        target_type: "generation",
        target_id: rated.id,
        rating: "up",
      },
    });
    await saveGeneration(user, "unrated", "rec-unrated");
    const carols = await saveGeneration(carol, "carol's", "rec-carol");
    await req("POST", "/v1/feedback", {
      token: carol,
      body: {
        target_type: "generation",
        target_id: carols.id,
        rating: "down",
      },
    });
    await req("POST", "/v1/feedback", {
      token: user,
      body: {
        target_type: "generation",
        target_id: "never-saved",
        rating: "down",
        snapshot: {
          config: { specification: "ghost" },
          diagram: "@startuml\n@enduml",
        },
      },
    });

    const response = await req("GET", "/v1/admin/generations", {
      token: admin,
    });
    expect(response.status).toBe(200);
    // The 4 rows created here plus the 2 demo generations seeded for the demo user.
    expect(response.headers.get("x-total-count")).toBe("6");
    const rows = (await response.json()) as Array<{
      source: string;
      id: string;
      name: string | null;
      username: string;
      rating: string | null;
      snapshot: unknown;
    }>;
    const byName = new Map(rows.map((r) => [r.name ?? r.id, r]));
    expect(byName.get("rated")).toMatchObject({
      source: "saved",
      username: "user",
      rating: "up",
      snapshot: null,
    });
    // Saved without feedback: both thumbs stay neutral.
    expect(byName.get("unrated")).toMatchObject({
      source: "saved",
      rating: null,
    });
    expect(byName.get("carol's")).toMatchObject({
      source: "saved",
      username: "carol",
      rating: "down",
    });
    const unsaved = rows.filter((r) => r.source === "feedback");
    expect(unsaved).toHaveLength(1);
    expect(unsaved[0].username).toBe("user");
    expect(unsaved[0].rating).toBe("down");
    expect(unsaved[0].snapshot).toMatchObject({
      config: { specification: "ghost" },
    });
  });

  it("is admin-only and reopens any user's record in full", async () => {
    expect((await req("GET", "/v1/admin/generations")).status).toBe(401);
    const user = await login("user");
    expect(
      (await req("GET", "/v1/admin/generations", { token: user })).status,
    ).toBe(403);
    const saved = await saveGeneration(user, "openable", "rec-open");
    const admin = await login("admin");
    const full = await req("GET", `/v1/admin/generations/${saved.id}`, {
      token: admin,
    });
    expect(full.status).toBe(200);
    const record = (await full.json()) as {
      config: { specification: string };
      diagram: string;
    };
    expect(record.config.specification).toBe("spec of openable");
    expect(record.diagram).toContain("@startuml");
    expect(
      (await req("GET", "/v1/admin/generations/missing", { token: admin }))
        .status,
    ).toBe(404);
    expect(
      (await req("GET", `/v1/admin/generations/${saved.id}`, { token: user }))
        .status,
    ).toBe(403);
  });

  it("keeps feedback of a deleted generation visible as unsaved (FK SET NULL mirror)", async () => {
    const user = await login("user");
    const admin = await login("admin");
    const saved = await saveGeneration(user, "doomed", "rec-doomed");
    await req("POST", "/v1/feedback", {
      token: user,
      body: { target_type: "generation", target_id: saved.id, rating: "up" },
    });
    expect(
      (await req("DELETE", `/v1/generations/${saved.id}`, { token: user }))
        .status,
    ).toBe(204);
    const rows = (await (
      await req("GET", "/v1/admin/generations", { token: admin })
    ).json()) as Array<{
      source: string;
      rating: string | null;
      snapshot: { config: { specification: string } } | null;
    }>;
    // The seeded demo rows stay saved; the deleted generation survives only as
    // its unsaved feedback row (the real gateway's FK is ON DELETE SET NULL).
    const unsaved = rows.filter((r) => r.source === "feedback");
    expect(unsaved).toHaveLength(1);
    expect(unsaved[0].rating).toBe("up");
    expect(unsaved[0].snapshot?.config.specification).toBe("spec of doomed");
  });
});

describe("mock gateway: admin evaluations (D5)", () => {
  async function saveEval(
    token: string,
    reportId: string,
    candidate = "@startuml\n[A] -- B\n@enduml",
  ) {
    const response = await req("POST", "/v1/evaluations", {
      token,
      body: {
        report: {
          id: reportId,
          request: { candidate },
          results: [{ metric: "syntax", family: "syntactic" }],
        },
      },
    });
    expect(response.status).toBe(201);
    return (await response.json()) as { id: string };
  }

  it("unions saved evaluations with rated-but-unsaved feedback", async () => {
    const admin = await login("admin");
    const user = await login("user");
    const rated = await saveEval(user, "e-rated");
    await req("POST", "/v1/feedback", {
      token: user,
      body: { target_type: "evaluation", target_id: rated.id, rating: "down" },
    });
    await saveEval(user, "e-unrated2");
    await req("POST", "/v1/feedback", {
      token: user,
      body: {
        target_type: "evaluation",
        target_id: "e-never",
        rating: "up",
        snapshot: {
          request: { candidate: "@startuml\n[X]\n@enduml" },
          results: [{ metric: "syntax" }],
        },
      },
    });

    const response = await req("GET", "/v1/admin/evaluations", {
      token: admin,
    });
    expect(response.status).toBe(200);
    const rows = (await response.json()) as Array<{
      source: string;
      id: string;
      username: string;
      rating: string | null;
      metrics: string[];
      snapshot: unknown;
    }>;
    const byId = new Map(rows.map((r) => [r.id, r]));
    expect(byId.get(rated.id)).toMatchObject({
      source: "saved",
      username: "user",
      rating: "down",
      metrics: ["syntax"],
      snapshot: null,
    });
    const unsaved = rows.filter((r) => r.source === "feedback");
    expect(unsaved).toHaveLength(1);
    expect(unsaved[0].username).toBe("user");
    expect(unsaved[0].rating).toBe("up");
    expect(unsaved[0].metrics).toEqual(["syntax"]);
    expect(unsaved[0].snapshot).toMatchObject({
      request: { candidate: "@startuml\n[X]\n@enduml" },
    });
  });

  it("is admin-only and reopens any user's evaluation in full", async () => {
    expect((await req("GET", "/v1/admin/evaluations")).status).toBe(401);
    const user = await login("user");
    expect(
      (await req("GET", "/v1/admin/evaluations", { token: user })).status,
    ).toBe(403);
    const saved = await saveEval(user, "e-open2");
    const admin = await login("admin");
    const full = await req("GET", `/v1/admin/evaluations/${saved.id}`, {
      token: admin,
    });
    expect(full.status).toBe(200);
    const body = (await full.json()) as {
      id: string;
      report: { request: { candidate: string } };
    };
    expect(body.id).toBe(saved.id);
    expect(body.report.request.candidate).toContain("@startuml");
    expect(
      (await req("GET", "/v1/admin/evaluations/missing", { token: admin }))
        .status,
    ).toBe(404);
  });

  it("keeps feedback of a deleted evaluation visible as unsaved (FK SET NULL mirror)", async () => {
    const user = await login("user");
    const admin = await login("admin");
    const saved = await saveEval(user, "e-doomed2");
    await req("POST", "/v1/feedback", {
      token: user,
      body: { target_type: "evaluation", target_id: saved.id, rating: "up" },
    });
    expect(
      (await req("DELETE", `/v1/evaluations/${saved.id}`, { token: user }))
        .status,
    ).toBe(204);
    const rows = (await (
      await req("GET", "/v1/admin/evaluations", { token: admin })
    ).json()) as Array<{
      source: string;
      rating: string | null;
      snapshot: { request: { candidate: string } } | null;
    }>;
    const unsaved = rows.filter((r) => r.source === "feedback");
    expect(unsaved).toHaveLength(1);
    expect(unsaved[0].rating).toBe("up");
    expect(unsaved[0].snapshot?.request.candidate).toContain("@startuml");
  });
});

describe("mock gateway: admin feedback export (D10)", () => {
  it("filters by target_type and paginates with X-Total-Count", async () => {
    const admin = await login("admin");
    const user = await login("user");
    await req("POST", "/v1/feedback", {
      token: user,
      body: {
        target_type: "generation",
        target_id: "g-x",
        rating: "up",
        snapshot: {},
      },
    });
    await req("POST", "/v1/feedback", {
      token: user,
      body: {
        target_type: "search",
        target_id: "s-x",
        rating: "down",
        snapshot: { query: "shop" },
      },
    });
    await req("POST", "/v1/feedback", {
      token: user,
      body: {
        target_type: "search",
        target_id: "s-y",
        rating: "up",
        snapshot: { query: "library" },
      },
    });

    // Default: every row, whatever the target type.
    const all = await req("GET", "/v1/admin/feedback", { token: admin });
    expect(all.status).toBe(200);
    const allRows = (await all.json()) as Array<{ target_type: string }>;
    expect(allRows).toHaveLength(3);
    expect(all.headers.get("x-total-count")).toBe("3");

    // The filter narrows the export; the total follows the filtered rows.
    const searches = await req("GET", "/v1/admin/feedback?target_type=search", {
      token: admin,
    });
    const searchRows = (await searches.json()) as Array<{
      target_type: string;
      target_id: string;
    }>;
    expect(searchRows).toHaveLength(2);
    expect(searchRows.every((r) => r.target_type === "search")).toBe(true);
    expect(searches.headers.get("x-total-count")).toBe("2");

    // Non-admins stay out.
    expect(
      (
        await req("GET", "/v1/admin/feedback?target_type=search", {
          token: user,
        })
      ).status,
    ).toBe(403);
  });
});

describe("mock gateway: admin model catalog", () => {
  it("probe status is 404 before any run", async () => {
    const admin = await login("admin");
    expect(
      (await req("GET", "/v1/admin/models/probe", { token: admin })).status,
    ).toBe(404);
  });

  it("lists the full catalog for admins and hides the hidden models from users", async () => {
    const admin = await login("admin");
    const user = await login("user");

    // The demo fixture hides one model (cohere-asr-mock, visible: false).
    const hidden = capabilities.models.find(
      (m) => m.model === "cohere-asr-mock",
    )!;
    expect(hidden.visible).toBe(false);

    const adminModels = (await (
      await req("GET", "/v1/admin/models", { token: admin })
    ).json()) as {
      models: Array<{ model: string }>;
      status: unknown;
      probe: null;
    };
    expect(adminModels.models.map((m) => m.model)).toContain("cohere-asr-mock");
    expect(adminModels.status).toBeTruthy();
    expect(adminModels.probe).toBeNull();

    const userPlane = await (await req("GET", "/v1/models")).json();
    expect(userPlane.map((m: { model: string }) => m.model)).not.toContain(
      "cohere-asr-mock",
    );
    const caps = (await (await req("GET", "/v1/capabilities")).json()) as {
      models: Array<{ model: string }>;
    };
    expect(caps.models.map((m) => m.model)).not.toContain("cohere-asr-mock");

    // Non-admins stay out of the admin plane.
    expect((await req("GET", "/v1/admin/models", { token: user })).status).toBe(
      403,
    );
    expect((await req("GET", "/v1/admin/models")).status).toBe(401);
  });

  it("patches visibility, display name and capabilities", async () => {
    const admin = await login("admin");
    const user = await login("user");

    const response = await req("PATCH", "/v1/admin/models/gemma-3-4b-pt", {
      token: admin,
      body: { visible: false, display_name: "Gemma PT", supports_tools: false },
    });
    expect(response.status).toBe(200);
    const patched = (await response.json()) as {
      visible: boolean;
      display_name: string;
      supports_tools: boolean;
    };
    expect(patched.visible).toBe(false);
    expect(patched.display_name).toBe("Gemma PT");
    expect(patched.supports_tools).toBe(false);

    // The user plane drops it right away; the admin plane keeps it (with the new fields).
    const userPlane = await (await req("GET", "/v1/models")).json();
    expect(userPlane.map((m: { model: string }) => m.model)).not.toContain(
      "gemma-3-4b-pt",
    );
    const adminModels = (await (
      await req("GET", "/v1/admin/models", { token: admin })
    ).json()) as { models: Array<Record<string, unknown>> };
    const listed = adminModels.models.find((m) => m.model === "gemma-3-4b-pt")!;
    expect(listed.visible).toBe(false);
    expect(listed.display_name).toBe("Gemma PT");

    // A null resets the nullable field again.
    const reset = await req("PATCH", "/v1/admin/models/gemma-3-4b-pt", {
      token: admin,
      body: { display_name: null },
    });
    expect(
      ((await reset.json()) as { display_name: null }).display_name,
    ).toBeNull();

    expect(
      (await req("PATCH", "/v1/admin/models/nope", { token: admin, body: {} }))
        .status,
    ).toBe(404);
    expect(
      (
        await req("PATCH", "/v1/admin/models/gemma-3-4b-pt", {
          token: user,
          body: { visible: false },
        })
      ).status,
    ).toBe(403);
  });

  it("simulates the capability check: one run at a time, edits refused while it runs", async () => {
    vi.useFakeTimers();
    try {
      const admin = await login("admin");
      const started = await req("POST", "/v1/admin/models/probe", {
        token: admin,
        body: {},
      });
      expect(started.status).toBe(202);
      const running = (await started.json()) as { state: string };
      expect(running.state).toBe("running");

      // A second run and any model edit are refused while it runs.
      expect(
        (
          await req("POST", "/v1/admin/models/probe", {
            token: admin,
            body: {},
          })
        ).status,
      ).toBe(409);
      expect(
        (
          await req("PATCH", "/v1/admin/models/qwen3.5-9b", {
            token: admin,
            body: { visible: false },
          })
        ).status,
      ).toBe(409);

      vi.advanceTimersByTime(2000);
      const done = (await (
        await req("GET", "/v1/admin/models/probe", { token: admin })
      ).json()) as {
        state: string;
        written: boolean;
        results: Array<{ model: string; status: string }>;
        finished_at: string | null;
      };
      expect(done.state).toBe("finished");
      expect(done.finished_at).toBeTruthy();
      expect(done.written).toBe(true);
      // The default run targets the visible, unverified llama.cpp models only.
      expect(done.results.length).toBeGreaterThan(0);
      for (const result of done.results) {
        const model = capabilities.models.find(
          (m) => m.model === result.model,
        )!;
        expect(model.model_host).toBe("llamacpp");
        expect(model.visible).not.toBe(false);
        expect(model.unverified).toBe(false); // the simulated write-back verified it
        expect(result.status).toBe("verified");
      }

      // After the run, edits work again.
      expect(
        (
          await req("PATCH", "/v1/admin/models/qwen3.5-9b", {
            token: admin,
            body: { visible: false },
          })
        ).status,
      ).toBe(200);
    } finally {
      vi.useRealTimers();
    }
  });
});
