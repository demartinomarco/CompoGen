/**
 * @component
 * Root layout component for the application.
 * Handles global styles, favicon, and theme switching via ModeWatcher.
 *
 * @prop {import('svelte').Snippet} children - The page content to be rendered.
 */
<script lang="ts">
  import "./layout.css";
  import favicon from "$lib/assets/favicon.svg";
  import { ModeWatcher } from "mode-watcher";
  let { children } = $props();
</script>

<svelte:head><link rel="icon" href={favicon} /></svelte:head>
<ModeWatcher />
{@render children()}
