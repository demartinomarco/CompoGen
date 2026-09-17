import { DIAGRAM_API_URL } from "$env/static/private";

const GENERATE_PATH = "/v1/diagrams/generate";

/**
 * Resolves a relative path to a full backend API endpoint for diagrams.
 * Cleans the base URL by removing the generation path and trailing slashes.
 *
 * @param path - The relative endpoint path to append to the base URL.
 * @returns The fully qualified backend API endpoint URL.
 */
export function diagramApiEndpoint(path: string): string {
  const baseUrl = DIAGRAM_API_URL.replace(
    new RegExp(`${GENERATE_PATH}/?$`),
    "",
  ).replace(/\/$/, "");

  return `${baseUrl}${path}`;
}
