/** Browser API client helpers: readable errors from gateway responses. */
import { describe, expect, it } from "vitest";
import { ApiError, randomItem, unwrap } from "./client";
import { errorDetail } from "./errors";

const response = (status: number, headers?: HeadersInit) =>
  new Response(null, { status, headers });

describe("unwrap", () => {
  it("returns the data of a successful call", () => {
    expect(unwrap({ data: { a: 1 }, response: response(200) })).toEqual({
      a: 1,
    });
  });

  it("throws ApiError with the gateway's detail and status", () => {
    let error: unknown;
    try {
      unwrap({ error: { detail: "Nope." }, response: response(422) });
    } catch (e) {
      error = e;
    }
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(422);
    expect((error as ApiError).message).toBe("Nope.");
  });

  it("maps 401 to a login hint and 429 to the retry delay", () => {
    expect(() =>
      unwrap({ error: { detail: "x" }, response: response(401) }),
    ).toThrow("Please log in first.");
    expect(() =>
      unwrap({ error: {}, response: response(429, { "retry-after": "12" }) }),
    ).toThrow("Rate limit reached. Retry in 12 s.");
    expect(() => unwrap({ error: {}, response: response(429) })).toThrow(
      "Rate limit reached.",
    );
  });

  it("a non-ok response without an error body still throws", () => {
    expect(() => unwrap({ response: response(500) })).toThrow(
      "Request failed (500).",
    );
  });
});

describe("randomItem", () => {
  it("404s when no (matching) dataset has items", async () => {
    await expect(
      randomItem([{ name: "a", items: [] }] as never),
    ).rejects.toMatchObject({ status: 404 });
    await expect(
      randomItem([{ name: "a", items: [{ id: "x" }] }] as never, "b"),
    ).rejects.toMatchObject({ status: 404 });
  });
});

describe("errorDetail", () => {
  it("joins constraint violations", () => {
    expect(
      errorDetail({
        detail: "Invalid.",
        violations: [{ message: "A." }, { message: "" }, { message: "B." }],
      }),
    ).toBe("A. B.");
  });

  it("formats FastAPI validation errors with their field path", () => {
    expect(
      errorDetail({
        detail: [
          { loc: ["body", "prompting", "k"], msg: "too big" },
          { loc: [], msg: "bad" },
        ],
      }),
    ).toBe("prompting.k: too big; bad");
  });

  it("falls back for unknown shapes", () => {
    expect(errorDetail(null, "fb")).toBe("fb");
    expect(errorDetail({ other: 1 })).toBe("Request failed.");
    expect(errorDetail({ detail: "plain" })).toBe("plain");
  });
});
