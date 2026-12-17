/**
 * Search snippets come with `<em>` highlights (Elasticsearch format). Escape everything, then re-enable
 * only `<em>`/`</em>` (rendered as <mark>), so snippets can be shown with {@html} safely.
 */
export function safeSnippet(snippet: string | null | undefined): string {
  if (!snippet) return "";
  const escaped = snippet
    .replace(/&(?!#?\w+;)/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
  return escaped
    .replace(/&lt;(em|mark)&gt;/g, "<mark>")
    .replace(/&lt;\/(em|mark)&gt;/g, "</mark>");
}
