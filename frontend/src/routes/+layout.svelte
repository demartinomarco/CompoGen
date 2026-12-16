<script lang="ts">
  import "./layout.css";
  import favicon from "$lib/assets/favicon.png";
  import { ModeWatcher, userPrefersMode } from "mode-watcher";
  import { page } from "$app/state";
  import { Toaster } from "$lib/components/ui/sonner/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import Navbar from "$lib/components/app/Navbar.svelte";
  import AuthDialog from "$lib/components/app/AuthDialog.svelte";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";

  let { data, children } = $props();

  // Evaluate pins itself to the viewport at xl (its three panes scroll inside
  // themselves); Generate at lg (its two panes scroll inside themselves, and
  // the inline settings panel must not size the row — C17). Other pages keep
  // the content-sized column (min-h-dvh) and scroll as one page.
  // overflow-clip, not overflow-hidden: hidden creates a scroll box that can
  // hold a scroll offset (Firefox did — C18), shifting the pinned content up
  // and exposing a body-colored band below; clip cuts without a scroll box.
  const pinned = $derived(
    page.url.pathname.startsWith("/evaluate")
      ? "xl:h-dvh xl:overflow-clip"
      : page.url.pathname.startsWith("/generate")
        ? "lg:h-dvh lg:overflow-clip"
        : "",
  );

  // Route guards redirect here with ?login=1 (see data/manage +page.server.ts).
  $effect(() => {
    if (page.url.searchParams.get("login") === "1" && !data.session.user) {
      authDialog.show("login", "Please log in to continue.");
    }
  });

  // Mirror an explicit theme choice to a cookie so SSR can render it (see
  // hooks.server.ts and the pre-paint script in app.html). "system" is never
  // written as a cookie — and an existing one is dropped, so the server stops
  // overriding the OS preference (toggleMode only yields light/dark today;
  // this keeps the layer correct if a "back to system" action is ever added).
  // Runs after mount ($effect never runs during SSR), so a choice restored
  // from localStorage re-syncs the cookie too (self-healing after it expired).
  $effect(() => {
    const mode = userPrefersMode.current;
    if (mode === "light" || mode === "dark") {
      document.cookie = `theme=${mode}; path=/; max-age=31536000; SameSite=Lax`;
    } else if (mode === "system") {
      document.cookie = "theme=; path=/; max-age=0; SameSite=Lax";
    }
  });
</script>

<svelte:head>
  <link rel="icon" type="image/png" href={favicon} />
  <title>CompoGen</title>
</svelte:head>
<!-- disableHeadScriptInjection: the pre-paint theme script in app.html is the
     single resolver (cookie → localStorage → OS preference); mode-watcher's own
     injected script would read localStorage only and could fight the
     server-rendered %theme% class. -->
<ModeWatcher disableHeadScriptInjection />
<!-- F1 (audit 2026-12-16): toasts live at the bottom-right with a 16px inset —
     never over the navbar or the toolbar band — and become bottom-center on
     phones (media query in layout.css). The container is click-through; see
     the pointer-events rules there. -->
<Toaster
  position="bottom-right"
  closeButton
  offset={{ bottom: "16px", right: "16px" }}
  mobileOffset={{ bottom: "16px" }}
/>
<Tooltip.Provider delayDuration={250}>
  <div class="flex min-h-dvh flex-col {pinned}">
    <Navbar session={data.session} links={data.links} mock={data.mock} />
    <main class="flex min-h-0 flex-1 flex-col">
      {@render children()}
    </main>
  </div>
  <AuthDialog mock={data.mock} />
</Tooltip.Provider>
