/** Mock search over the dataset fixtures (BM25 for lexical, term overlap for "semantic"/"structural"). */
import type {
  QueryType,
  SearchHit,
  SearchMode,
  SearchPage,
  SearchRequest,
  SearchTarget,
} from "$lib/api/schema";
import { diagramTerms, parsePlantUml } from "$lib/plantuml/parse";
import { capabilities, items } from "./data";
import {
  bm25,
  jaccard,
  pseudoEmbeddingSimilarity,
  round,
  snippet,
  termSet,
} from "./text";

export function allowedModes(target: SearchTarget, queryType: QueryType) {
  return capabilities.search_modes.find(
    (r) => r.target === target && r.query_type === queryType,
  );
}

function queryText(query: string, queryType: QueryType): string {
  return queryType === "diagram"
    ? diagramTerms(parsePlantUml(query)).join(" ")
    : query;
}

export function search(request: SearchRequest): SearchPage | { error: string } {
  const rule = allowedModes(request.target, request.query_type);
  const mode: SearchMode = request.mode ?? rule?.default ?? "lexical";
  if (rule && !rule.modes.includes(mode)) {
    return {
      error: `Mode ${mode} is not available for ${request.target} from ${request.query_type}.`,
    };
  }
  const pool = items.filter(
    (i) =>
      (!request.datasets?.length || request.datasets.includes(i.dataset)) &&
      !(request.exclude_item_ids ?? []).includes(i.item_id),
  );
  const q = queryText(request.query, request.query_type);
  let hits: SearchHit[] = [];

  if (request.target === "specifications") {
    const scores =
      mode === "lexical"
        ? bm25(
            q,
            pool.map((i) => i.specification),
          )
        : pool.map((i) => pseudoEmbeddingSimilarity(q, i.specification));
    hits = pool.map((item, idx) => ({
      id: item.item_id,
      item_id: item.item_id,
      dataset: item.dataset,
      kind: "specification" as const,
      source: "dataset",
      title: item.title,
      score: round(scores[idx]),
      snippet:
        request.with_snippets !== false ? snippet(item.specification, q) : null,
      alternatives: item.diagrams.map((d) => d.diagram_id),
    }));
  } else {
    const queryTerms = termSet(q);
    const queryParsed =
      request.query_type === "diagram" ? parsePlantUml(request.query) : null;
    for (const item of pool) {
      for (const diagram of item.diagrams) {
        const parsed = parsePlantUml(diagram.content);
        const terms = diagramTerms(parsed);
        let score: number;
        if (mode === "structural" && queryParsed) {
          const shape = (p: typeof parsed) => [
            p.components.length,
            p.interfaces.length,
            p.provides.length + p.requires.length,
          ];
          const a = shape(queryParsed);
          const b = shape(parsed);
          const shapeSim =
            1 -
            a.reduce(
              (s, x, i) => s + Math.abs(x - b[i]) / Math.max(1, x, b[i]),
              0,
            ) /
              3;
          score =
            0.5 * shapeSim +
            0.5 * jaccard(queryTerms, termSet(terms.join(" ")));
        } else {
          score = pseudoEmbeddingSimilarity(q, terms.join(" "));
        }
        const matched = terms.filter((t) =>
          [...termSet(t)].some((x) => queryTerms.has(x)),
        );
        hits.push({
          id: `${item.item_id}/${diagram.diagram_id}`,
          item_id: item.item_id,
          dataset: item.dataset,
          kind: "diagram",
          diagram_id: diagram.diagram_id,
          source: "dataset",
          title: `${item.title} · ${diagram.diagram_id}`,
          score: round(score),
          snippet:
            request.with_snippets !== false
              ? matched.length
                ? `Matched: ${matched
                    .slice(0, 8)
                    .map((t) => `<mark>${t.replace(/[<>&"']/g, "")}</mark>`)
                    .join(", ")}`
                : `${parsed.components.length} components, ${parsed.interfaces.length} interfaces`
              : null,
          alternatives: item.diagrams.map((d) => d.diagram_id),
        });
      }
    }
  }
  hits = hits.filter((h) => h.score > 0).sort((a, b) => b.score - a.score);
  const page = Math.max(1, request.page ?? 1);
  const size = Math.max(1, Math.min(50, request.page_size ?? 10));
  return {
    target: request.target,
    query_type: request.query_type,
    mode,
    hits: hits.slice((page - 1) * size, page * size),
    total: hits.length,
    page,
    page_size: size,
    index_version: "mock-1",
    embedding_model: mode === "lexical" ? null : "embeddinggemma-2",
    warnings: [],
  };
}
