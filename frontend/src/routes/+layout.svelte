<script lang="ts">
  import "./layout.css";
  import favicon from "$lib/assets/favicon.svg";
  import { ModeWatcher } from "mode-watcher";
  import { page } from "$app/state";
  import { Toaster } from "$lib/components/ui/sonner/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import Navbar from "$lib/components/app/Navbar.svelte";
  import AuthDialog from "$lib/components/app/AuthDialog.svelte";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";

  let { data, children } = $props();

  // Evaluate pins itself to the viewport at xl: its panes scroll inside
  // themselves, so the page must not be sized by their content. Other pages
  // keep the content-sized column (min-h-dvh) and scroll as one page.
  const pinned = $derived(page.url.pathname.startsWith("/evaluate"));

  // Route guards redirect here with ?login=1 (see data/manage +page.server.ts).
  $effect(() => {
    if (page.url.searchParams.get("login") === "1" && !data.session.user) {
      authDialog.show("login", "Please log in to continue.");
    }
  });
</script>

<svelte:head>
  <link rel="icon" href={favicon} />
  <title>CompoGen</title>
</svelte:head>
<ModeWatcher />
<Toaster position="top-center" closeButton />
<Tooltip.Provider delayDuration={250}>
  <div
    class="flex min-h-dvh flex-col {pinned
      ? 'xl:h-dvh xl:overflow-hidden'
      : ''}"
  >
    <Navbar session={data.session} links={data.links} mock={data.mock} />
    <main class="flex min-h-0 flex-1 flex-col">
      {@render children()}
    </main>
  </div>
  <AuthDialog mock={data.mock} />
</Tooltip.Provider>
