import { goto } from "$app/navigation";
import { page } from "$app/state";

/**
 * Drops query parameters from the current URL without a navigation round-trip:
 * `replaceState` keeps the history entry (Clear all is not a navigation),
 * `keepFocus` keeps the user where they clicked. One-shot URL markers — the
 * data page's `?from=` handoff marker, nothing else reads it — go stale the
 * moment the page they describe is reset or cleared; this returns the URL to
 * the pristine state along with the page content.
 */
export function stripQueryParams(...names: string[]) {
  const url = new URL(page.url);
  if (!names.some((n) => url.searchParams.has(n))) return;
  for (const n of names) url.searchParams.delete(n);
  void goto(url.pathname + url.search, {
    replaceState: true,
    keepFocus: true,
  });
}
