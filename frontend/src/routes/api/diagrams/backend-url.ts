import { DIAGRAM_API_URL } from "$env/static/private";

const GENERATE_PATH = "/v1/diagrams/generate";

export function diagramApiEndpoint(path: string): string {
  const baseUrl = DIAGRAM_API_URL.replace(
    new RegExp(`${GENERATE_PATH}/?$`),
    "",
  ).replace(/\/$/, "");

  return `${baseUrl}${path}`;
}
