import type { LayoutServerLoad } from "./$types";
import { env } from "$env/dynamic/public";
import { mockEnabled } from "$lib/server/config";

export const load: LayoutServerLoad = ({ locals }) => ({
  session: locals.session,
  mock: mockEnabled(),
  links: {
    // The repository URL and the project page are project constants: default
    // them so the navbar links are live out of the box; PUBLIC_GITHUB_URL and
    // PUBLIC_PROJECT_URL still override.
    github:
      env.PUBLIC_GITHUB_URL || "https://github.com/demartinomarco/CompoGen",
    project:
      env.PUBLIC_PROJECT_URL ||
      "https://exemplars.vdl-ws-2.sdq.kastel.kit.edu/exemplars/compogen/",
    docs: env.PUBLIC_DOCS_URL || "",
  },
});
