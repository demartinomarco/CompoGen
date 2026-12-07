/**
 * Test helper: an in-memory `Storage` for the browser-only stores, which read
 * `sessionStorage`/`localStorage` at construction time (node has neither).
 */
import { vi } from "vitest";

export class MemoryStorage implements Storage {
  private data = new Map<string, string>();

  get length() {
    return this.data.size;
  }
  clear() {
    this.data.clear();
  }
  getItem(key: string) {
    return this.data.has(key) ? this.data.get(key)! : null;
  }
  key(index: number) {
    return [...this.data.keys()][index] ?? null;
  }
  removeItem(key: string) {
    this.data.delete(key);
  }
  setItem(key: string, value: string) {
    this.data.set(key, String(value));
  }
}

/**
 * Stubs fresh session/local storages on `globalThis` and returns them; undo
 * with `vi.unstubAllGlobals()`.
 */
export function installStorages() {
  const session = new MemoryStorage();
  const local = new MemoryStorage();
  vi.stubGlobal("sessionStorage", session);
  vi.stubGlobal("localStorage", local);
  return { session, local };
}
