/**
 * Mock gateway data: fixtures generated from the backend (`npm run gen:mock-fixtures`) plus in-memory
 * state (users, sessions, saved generations/evaluations, feedback) that survives dev-server HMR.
 */
import capabilitiesFixture from "./fixtures/capabilities.json";
import metricsFixture from "./fixtures/metrics.json";
import itemsFixture from "./fixtures/items.json";
import type {
  CapabilitiesResponse,
  DatasetInfo,
  SavedEvaluation,
  Feedback,
  GenerationRecord,
  ItemDetail,
  MetricsCatalog,
  ModelCapabilities,
  UserPublic,
} from "$lib/api/schema";

/** Extra models (not served by the owner's endpoint) to exercise the constraint UI in the demo. */
const EXTRA_MODELS: ModelCapabilities[] = [
  {
    location: "local",
    model_host: "llamacpp",
    group: "gemma",
    name: "Gemma 3 4B PT (mock, text-only)",
    display_name: "Gemma PT (demo display name)",
    model: "gemma-3-4b-pt",
    supports_system_prompt: false,
    supports_thinking: false,
    supports_tools: false,
    supports_gcd: true,
    prompt_formats: ["text"],
    context_size: 8192,
    embedding: false,
    available: true,
    unverified: false,
    visible: true,
    thinking_off_alias: null,
    notes: "Mock entry: pre-trained model, text completion only.",
  },
  {
    location: "remote",
    model_host: "gemini",
    group: "gemini",
    name: "Gemini 3.1 Flash Lite (mock)",
    model: "gemini-3.1-flash-lite",
    supports_system_prompt: true,
    supports_thinking: true,
    supports_tools: true,
    supports_gcd: false,
    prompt_formats: ["chat"],
    context_size: 1048576,
    embedding: false,
    available: true,
    unverified: true,
    visible: true,
    thinking_off_alias: null,
    notes: "Mock entry: API model (grammar prompting only, no GCD).",
  },
  {
    // Demo of the admin visibility control (C23): a non-text model of the endpoint that the
    // picker must not offer — hidden here, listed (and re-shown) on the admin Models tab.
    location: "local",
    model_host: "llamacpp",
    group: "other",
    name: "Cohere Transcribe 2B multilingual (mock, ASR)",
    model: "cohere-asr-mock",
    supports_system_prompt: false,
    supports_thinking: false,
    supports_tools: false,
    supports_gcd: false,
    prompt_formats: ["chat"],
    context_size: 4096,
    embedding: false,
    available: true,
    unverified: true,
    visible: false,
    thinking_off_alias: null,
    notes: "Mock entry: speech-to-text model, hidden from the model picker.",
  },
];

export const capabilities: CapabilitiesResponse = {
  ...(capabilitiesFixture as unknown as CapabilitiesResponse),
  models: [
    ...(capabilitiesFixture as unknown as CapabilitiesResponse).models,
    ...EXTRA_MODELS,
  ],
};

export const metricsCatalog = metricsFixture as unknown as MetricsCatalog;
export const items = itemsFixture as ItemDetail[];

export const datasets: DatasetInfo[] = [
  ...new Set(items.map((i) => i.dataset)),
].map((name) => ({
  name,
  items: items
    .filter((i) => i.dataset === name)
    .map((i) => ({
      id: i.item_id,
      name: i.title,
      // Mirror the gateway: only `base` diagrams are base alternatives (items may also
      // carry stand-in variants such as shuffle_rename).
      base_diagram_ids: i.diagrams
        .filter((d) => d.diagram_id.endsWith("_base"))
        .map((d) => d.diagram_id),
    })),
}));

export type MockUser = UserPublic & { password: string };

type MockState = {
  users: MockUser[];
  sessions: Map<string, string>;
  /** Every generation produced (transient + saved), by id. */
  records: Map<string, GenerationRecord>;
  saved: Map<
    string,
    { userId: string; name: string; recordId: string; createdAt: string }
  >;
  evaluations: Map<string, SavedEvaluation & { user_id: string }>;
  feedback: Feedback[];
};

const KEY = Symbol.for("compogen.mock.state");
const globalStore = globalThis as unknown as Record<symbol, MockState>;

function initialState(): MockState {
  const now = new Date();
  const daysAgo = (n: number) =>
    new Date(now.getTime() - n * 86_400_000).toISOString();
  const state: MockState = {
    users: [
      {
        id: "u-admin",
        username: "admin",
        password: "admin",
        is_admin: true,
        is_authorized: true,
        created_at: daysAgo(30),
        last_login: daysAgo(1),
      },
      {
        id: "u-user",
        username: "user",
        password: "user",
        is_admin: false,
        is_authorized: true,
        created_at: daysAgo(12),
        last_login: daysAgo(2),
      },
      {
        id: "u-pending",
        username: "pending",
        password: "pending",
        is_admin: false,
        is_authorized: false,
        created_at: daysAgo(1),
        last_login: null,
      },
    ],
    sessions: new Map(),
    records: new Map(),
    saved: new Map(),
    evaluations: new Map(),
    feedback: [],
  };
  // Two saved generations for the demo user so the Data page is not empty.
  items.slice(0, 2).forEach((item, index) => {
    const id = `g-demo-${index + 1}`;
    const record: GenerationRecord = {
      id,
      created_at: daysAgo(5 - index * 3),
      config: {
        specification: item.specification,
        source_item_id: item.item_id,
        model: { host: "llamacpp", model: "qwen3.5-9b", location: "local" },
      },
      adjustments: [],
      examples: [],
      excluded_item_ids: [item.item_id],
      trace: [],
      diagram: item.diagrams[0]?.content ?? null,
      raw_output: item.diagrams[0]?.content ?? null,
      best_effort: false,
      timings: { total_ms: 8200 },
      token_usage: {
        input_tokens: 1800,
        output_tokens: 420,
        total_tokens: 2220,
        reasoning_tokens: 0,
      },
      template_hashes: {},
    };
    state.records.set(id, record);
    state.saved.set(id, {
      userId: "u-user",
      name:
        index === 0 ? "Student matching platform" : "Event recommendation app",
      recordId: id,
      createdAt: record.created_at!,
    });
  });
  return state;
}

export function mockState(): MockState {
  globalStore[KEY] ??= initialState();
  return globalStore[KEY];
}

export function publicUser(user: MockUser): UserPublic {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { password, ...rest } = user;
  return rest;
}

export function newId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
}
