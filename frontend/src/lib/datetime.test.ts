import { describe, expect, it } from "vitest";
import { formatDateTime, formatTime } from "./datetime";

describe("datetime format", () => {
  // Built in local time so the expectation holds in any TZ.
  const iso = new Date(2026, 11, 15, 18, 38, 9).toISOString();

  it("renders dd.mm.yyyy with a 24-hour time", () => {
    expect(formatDateTime(iso)).toBe("15.12.2026 18:38");
  });

  it("keeps seconds on request", () => {
    expect(formatDateTime(iso, true)).toBe("15.12.2026 18:38:09");
    expect(formatTime(iso, true)).toBe("18:38:09");
  });

  it("renders a bare 24-hour time", () => {
    expect(formatTime(iso)).toBe("18:38");
  });

  it("never shows am/pm", () => {
    const evening = new Date(2026, 11, 15, 23, 5).toISOString();
    expect(formatDateTime(evening)).not.toMatch(/[ap]\.?m\.?/i);
  });

  it("falls back gracefully", () => {
    expect(formatDateTime(null)).toBe("–");
    expect(formatTime(undefined)).toBe("–");
    expect(formatDateTime("not a date")).toBe("not a date");
  });
});
