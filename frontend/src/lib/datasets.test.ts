import { describe, expect, it } from "vitest";
import { toggleDataset } from "./datasets";

const ALL = ["a", "b", "c"];

describe("toggleDataset", () => {
  it("unchecking one dataset from 'all' yields the explicit remainder", () => {
    expect(toggleDataset(null, ALL, "b", false)).toEqual(["a", "c"]);
  });

  it("unchecking the last dataset yields an explicit empty selection, not 'all'", () => {
    expect(toggleDataset(["a"], ALL, "a", false)).toEqual([]);
    expect(toggleDataset(null, ALL, "a", false)).toEqual(["b", "c"]);
  });

  it("checking a dataset onto an empty selection works", () => {
    expect(toggleDataset([], ALL, "a", true)).toEqual(["a"]);
  });

  it("selecting every dataset normalizes to null (all)", () => {
    expect(toggleDataset(["a", "b"], ALL, "c", true)).toBeNull();
  });

  it("checking an already-checked dataset leaves the selection unchanged", () => {
    expect(toggleDataset(["a", "b"], ALL, "a", true)).toEqual(["a", "b"]);
  });

  it("treats an undefined selection as 'all'", () => {
    expect(toggleDataset(undefined, ALL, "c", false)).toEqual(["a", "b"]);
  });
});
