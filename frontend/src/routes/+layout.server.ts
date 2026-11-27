import type { LayoutServerLoad } from "./$types";
import { env } from "$env/dynamic/public";
import { mockEnabled } from "$lib/server/config";

export const load: LayoutServerLoad = ({ locals }) => ({
  session: locals.session,
  mock: mockEnabled(),
  links: {
    github: env.PUBLIC_GITHUB_URL || "",
    project: env.PUBLIC_PROJECT_URL || "",
    docs: env.PUBLIC_DOCS_URL || "",
  },
});
