// The page state lives in a module-scoped runes store (lib/stores/*.svelte.ts)
// so it survives client-side navigation. Module-scope state would be shared
// across requests on the server, so the page renders client-side only. The
// server load (loadCatalog) still runs for the initial `data`.
export const ssr = false;
