/** Tiny text utilities for the mock search and evaluation (BM25-ish scoring, snippets). */

const STOP = new Set(
  "a an and are as at be by can for from has have in into is it its of on or that the their them they this to was were will with which who should must may each also any all other such been not only than then there these through user users system".split(
    " ",
  ),
);

export function tokenize(text: string): string[] {
  return text
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .map((t) => t.replace(/(ing|ers|er|es|s)$/, ""))
    .filter((t) => t.length > 2 && !STOP.has(t));
}

export function termSet(text: string): Set<string> {
  return new Set(tokenize(text));
}

export function jaccard(a: Set<string>, b: Set<string>): number {
  if (!a.size || !b.size) return 0;
  let inter = 0;
  for (const t of a) if (b.has(t)) inter++;
  return inter / (a.size + b.size - inter);
}

/** BM25 over a small corpus. */
export function bm25(query: string, docs: string[]): number[] {
  const k1 = 1.2;
  const b = 0.75;
  const tokenized = docs.map(tokenize);
  const avg =
    tokenized.reduce((s, d) => s + d.length, 0) / Math.max(1, tokenized.length);
  const df = new Map<string, number>();
  for (const doc of tokenized)
    for (const t of new Set(doc)) df.set(t, (df.get(t) ?? 0) + 1);
  const q = [...new Set(tokenize(query))];
  return tokenized.map((doc) => {
    const tf = new Map<string, number>();
    for (const t of doc) tf.set(t, (tf.get(t) ?? 0) + 1);
    let score = 0;
    for (const term of q) {
      const f = tf.get(term) ?? 0;
      if (!f) continue;
      const n = df.get(term) ?? 0;
      const idf = Math.log(1 + (docs.length - n + 0.5) / (n + 0.5));
      score +=
        (idf * f * (k1 + 1)) / (f + k1 * (1 - b + (b * doc.length) / avg));
    }
    return score;
  });
}

/** Cosine-like similarity on term sets, squashed into the typical embedding range [0.3, 0.95]. */
export function pseudoEmbeddingSimilarity(a: string, b: string): number {
  const ta = termSet(a);
  const tb = termSet(b);
  if (!ta.size || !tb.size) return 0.3;
  let inter = 0;
  for (const t of ta) if (tb.has(t)) inter++;
  const cos = inter / Math.sqrt(ta.size * tb.size);
  return round(0.3 + 0.65 * Math.min(1, cos * 1.6));
}

export function round(value: number, digits = 3): number {
  const f = 10 ** digits;
  return Math.round(value * f) / f;
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

/** Best-matching sentence, HTML-escaped, with `<mark>` highlights (the M2 snippet format). */
export function snippet(text: string, query: string, maxLength = 240): string {
  const q = termSet(query);
  const sentences = text.split(/(?<=[.!?])\s+/);
  let best = sentences[0] ?? "";
  let bestScore = -1;
  for (const sentence of sentences) {
    const score = tokenize(sentence).filter((t) => q.has(t)).length;
    if (score > bestScore) {
      best = sentence;
      bestScore = score;
    }
  }
  if (best.length > maxLength)
    best = best.slice(0, maxLength).replace(/\s+\S*$/, "") + " …";
  return best
    .split(/(\s+)/)
    .map((word) => {
      const tokens = tokenize(word);
      const hit = tokens.length > 0 && tokens.some((t) => q.has(t));
      return hit ? `<mark>${escapeHtml(word)}</mark>` : escapeHtml(word);
    })
    .join("");
}
