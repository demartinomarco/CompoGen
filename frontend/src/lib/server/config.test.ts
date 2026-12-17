/** Runtime configuration from env vars (adapter-node image). */
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  env: {} as Record<string, string | undefined>,
  dev: false,
}));
vi.mock("$env/dynamic/private", () => ({
  get env() {
    return state.env;
  },
}));
vi.mock("$app/environment", () => ({
  get dev() {
    return state.dev;
  },
}));

const { apiBaseUrl, mockEnabled, plantumlServerUrl, secureCookies } =
  await import("./config");

beforeEach(() => {
  state.env = {};
  state.dev = false;
});

describe("apiBaseUrl", () => {
  it("is null when unset and strips trailing slashes", () => {
    expect(apiBaseUrl()).toBeNull();
    state.env.API_URL = " http://api:8000// ";
    expect(apiBaseUrl()).toBe("http://api:8000");
  });

  it("accepts the legacy DIAGRAM_API_URL with its old endpoint suffix", () => {
    state.env.DIAGRAM_API_URL = "http://api:8000/v1/diagrams/generate/";
    expect(apiBaseUrl()).toBe("http://api:8000");
    state.env.API_URL = "http://new:1";
    expect(apiBaseUrl()).toBe("http://new:1");
  });
});

describe("mockEnabled", () => {
  it("an explicit MOCK_API wins", () => {
    state.env.MOCK_API = "TRUE";
    state.env.API_URL = "http://api:8000";
    expect(mockEnabled()).toBe(true);
    state.env.MOCK_API = "0";
    state.dev = true;
    state.env.API_URL = "";
    expect(mockEnabled()).toBe(false);
  });

  it("unset: mock only in dev without a gateway URL", () => {
    expect(mockEnabled()).toBe(false);
    state.dev = true;
    expect(mockEnabled()).toBe(true);
    state.env.API_URL = "http://api:8000";
    expect(mockEnabled()).toBe(false);
  });
});

describe("plantumlServerUrl / secureCookies", () => {
  it("normalizes the PlantUML server URL", () => {
    expect(plantumlServerUrl()).toBeNull();
    state.env.PLANTUML_SERVER_URL = "http://plantuml:8080/";
    expect(plantumlServerUrl()).toBe("http://plantuml:8080");
  });

  it("secure cookies default to on outside dev", () => {
    expect(secureCookies()).toBe(true);
    state.dev = true;
    expect(secureCookies()).toBe(false);
    state.env.SESSION_COOKIE_SECURE = "1";
    expect(secureCookies()).toBe(true);
  });
});
