/**
 * C19: render failures come back as the server's text report, never as its error image.
 * The /svg/ call passes diagrams through; a non-ok answer triggers the /txt/ report call.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { encodePlantUml } from "$lib/server/plantuml";

const config = vi.hoisted(() => ({
  server: "http://plantuml.test" as string | null,
}));
vi.mock("$lib/server/config", () => ({
  plantumlServerUrl: () => config.server,
}));

const { POST } = await import("./+server");

const fetchMock = vi.fn();

/** A realistic /txt/ report (plantuml-server 1.2026.10): boilerplate, then the report. */
const REPORT = [
  "     Welcome to PlantUML!",
  "     You can start with a simple UML Diagram like:",
  "     Bob->Alice: Hello",
  "     Or",
  "     class Example",
  "     PlantUML version 1.2026.10 / a00edda [2026-11-11 11:25:09 UTC]",
  "      [From string (line 2) ]",
  "     @startuml",
  "     ^^^^",
  "     Alice !!!",
  "      Syntax Error? (Assumed diagram type: sequence)",
].join("\n");

const BAD = "@startuml\nAlice !!!\n@enduml";

function post(source: unknown) {
  const event = {
    request: new Request("http://localhost/api/render", {
      method: "POST",
      body: JSON.stringify({ source }),
    }),
    fetch: fetchMock,
  };
  return POST(event as unknown as Parameters<typeof POST>[0]);
}

beforeEach(() => {
  config.server = "http://plantuml.test";
  fetchMock.mockReset();
});

describe("POST /api/render", () => {
  it("passes a rendered diagram through as SVG", async () => {
    fetchMock.mockResolvedValue(new Response("<svg>x</svg>", { status: 200 }));
    const res = await post("@startuml\nA -> B\n@enduml");
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("image/svg+xml");
    expect(await res.text()).toBe("<svg>x</svg>");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe(
      `http://plantuml.test/svg/${encodePlantUml("@startuml\nA -> B\n@enduml")}`,
    );
  });

  it("reports a syntax error as the text report, not as the error image", async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response("<svg>error image</svg>", { status: 400 }),
      )
      .mockResolvedValueOnce(
        new Response(REPORT, {
          status: 400,
          headers: { "content-type": "text/plain;charset=utf-8" },
        }),
      );
    const res = await post(BAD);
    expect(res.status).toBe(422);
    expect(res.headers.get("content-type")).toContain("application/json");
    const body = await res.json();
    expect(body.detail).toContain("[From string (line 2) ]");
    expect(body.detail).toContain("Alice !!!");
    expect(body.detail).toContain("Syntax Error?");
    // The fixed boilerplate is stripped.
    expect(body.detail).not.toContain("Welcome to PlantUML");
    expect(body.detail).not.toContain("Bob->Alice");
    // The report is asked for from /txt/ with the same encoded source.
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[1][0]).toBe(
      `http://plantuml.test/txt/${encodePlantUml(BAD)}`,
    );
  });

  it("falls back to a generic message when the report cannot be fetched", async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response("<svg>error image</svg>", { status: 400 }),
      )
      .mockRejectedValueOnce(new Error("ECONNREFUSED"));
    const res = await post(BAD);
    expect(res.status).toBe(422);
    const body = await res.json();
    expect(body.detail).toBe("PlantUML server error (400).");
  });

  it("rejects unsafe directives before calling the server", async () => {
    const res = await post("!include secret.pum\n@startuml\n@enduml");
    expect(res.status).toBe(422);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("maps an ok-but-not-svg answer to 502", async () => {
    fetchMock.mockResolvedValue(
      new Response("gateway says hi", { status: 200 }),
    );
    const res = await post("@startuml\n@enduml");
    expect(res.status).toBe(502);
  });

  it("maps an unreachable server to 502", async () => {
    fetchMock.mockRejectedValue(new Error("ECONNREFUSED"));
    const res = await post("@startuml\n@enduml");
    expect(res.status).toBe(502);
    const body = await res.json();
    expect(body.detail).toContain("unreachable");
  });

  it("rejects a missing source without calling the server", async () => {
    const res = await post("   ");
    expect(res.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
