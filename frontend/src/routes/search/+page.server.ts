import type { PageServerLoad } from "./$types";
import { loadCatalog } from "$lib/server/catalog";

export const load: PageServerLoad = async ({ locals }) =>
  loadCatalog(locals.token, { metrics: false });
