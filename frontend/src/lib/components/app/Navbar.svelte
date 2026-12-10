<script lang="ts">
  import { page } from "$app/state";
  import { goto, invalidateAll } from "$app/navigation";
  import { Button } from "$lib/components/ui/button/index.js";
  import * as DropdownMenu from "$lib/components/ui/dropdown-menu/index.js";
  import * as Sheet from "$lib/components/ui/sheet/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import ThemeToggle from "./ThemeToggle.svelte";
  import logo from "$lib/assets/logo.png";
  import PasswordDialog from "./PasswordDialog.svelte";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";
  import type { SessionInfo } from "$lib/api/schema";
  import GithubLogo from "phosphor-svelte/lib/GithubLogo";
  import GlobeIcon from "@lucide/svelte/icons/globe";
  import BookOpenIcon from "@lucide/svelte/icons/book-open";
  import MenuIcon from "@lucide/svelte/icons/menu";
  import LogInIcon from "@lucide/svelte/icons/log-in";
  import LogOutIcon from "@lucide/svelte/icons/log-out";
  import CircleUserIcon from "@lucide/svelte/icons/circle-user";
  import KeyRoundIcon from "@lucide/svelte/icons/key-round";
  import { toast } from "svelte-sonner";

  let {
    session,
    links,
    mock = false,
  }: {
    session: SessionInfo;
    links: { github: string; project: string; docs: string };
    mock?: boolean;
  } = $props();

  let mobileOpen = $state(false);
  let passwordOpen = $state(false);

  const user = $derived(session.user);
  const nav = $derived(
    [
      { href: "/generate", label: "Generate", show: true },
      { href: "/evaluate", label: "Evaluate", show: true },
      { href: "/search", label: "Search", show: true },
      { href: "/data", label: "Data", show: Boolean(user) },
      { href: "/manage", label: "Manage", show: Boolean(user?.is_admin) },
    ].filter((item) => item.show),
  );
  const external = $derived([
    { href: links.github, label: "GitHub repository", icon: "github" },
    { href: links.project, label: "Project page", icon: "project" },
    { href: links.docs, label: "Documentation", icon: "docs" },
  ]);

  function active(href: string) {
    return (
      page.url.pathname === href || page.url.pathname.startsWith(href + "/")
    );
  }

  async function logout() {
    await fetch("/api/v1/auth/logout", { method: "POST" });
    toast.success("Logged out");
    await invalidateAll();
    if (active("/data") || active("/manage")) await goto("/generate");
  }
</script>

{#snippet externalIcon(icon: string)}
  {#if icon === "github"}
    <GithubLogo class="size-[1.15rem]" />
  {:else if icon === "project"}
    <GlobeIcon class="size-[1.15rem]" />
  {:else}
    <BookOpenIcon class="size-[1.15rem]" />
  {/if}
{/snippet}

<header
  class="sticky top-0 z-40 border-b bg-background/90 backdrop-blur supports-[backdrop-filter]:bg-background/70"
>
  <div class="flex h-14 items-center gap-2 px-3 md:px-5">
    <Button
      variant="ghost"
      size="icon"
      class="md:hidden"
      aria-label="Open navigation"
      onclick={() => (mobileOpen = true)}
    >
      <MenuIcon class="size-5" />
    </Button>
    <a
      href="/generate"
      class="mr-3 flex items-center gap-2 font-heading text-base font-semibold tracking-tight"
    >
      <img src={logo} alt="" class="size-8 shrink-0 object-contain" />
      CompoGen
    </a>
    {#if mock}
      <Tooltip.Root>
        <Tooltip.Trigger>
          {#snippet child({ props })}
            <Badge
              {...props}
              variant="outline"
              class="hidden text-[10px] sm:inline-flex"
            >
              mock data
            </Badge>
          {/snippet}
        </Tooltip.Trigger>
        <Tooltip.Content>
          The backend gateway is mocked (MOCK_API). Results are illustrative.
        </Tooltip.Content>
      </Tooltip.Root>
    {/if}
    <nav class="hidden items-center gap-1 md:flex" aria-label="Main">
      {#each nav as item (item.href)}
        <a
          href={item.href}
          aria-current={active(item.href) ? "page" : undefined}
          class="rounded-md px-3 py-1.5 text-sm font-medium transition-colors hover:bg-muted {active(
            item.href,
          )
            ? 'bg-muted text-foreground'
            : 'text-muted-foreground'}"
        >
          {item.label}
        </a>
      {/each}
    </nav>

    <div class="ml-auto flex items-center gap-1">
      <div class="hidden items-center sm:flex">
        {#each external as link (link.label)}
          <Tooltip.Root>
            <Tooltip.Trigger>
              {#snippet child({ props })}
                {#if link.href}
                  <a
                    {...props}
                    href={link.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={link.label}
                    class="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
                  >
                    {@render externalIcon(link.icon)}
                  </a>
                {:else}
                  <span
                    {...props}
                    role="link"
                    aria-disabled="true"
                    aria-label="{link.label} (not available yet)"
                    tabindex="0"
                    class="inline-flex size-8 cursor-not-allowed items-center justify-center rounded-md text-muted-foreground/40"
                  >
                    {@render externalIcon(link.icon)}
                  </span>
                {/if}
              {/snippet}
            </Tooltip.Trigger>
            <Tooltip.Content>
              {link.href ? link.label : `${link.label} (coming soon)`}
            </Tooltip.Content>
          </Tooltip.Root>
        {/each}
      </div>
      <ThemeToggle />
      {#if user}
        <DropdownMenu.Root>
          <DropdownMenu.Trigger>
            {#snippet child({ props })}
              <Button {...props} variant="ghost" class="gap-2 px-2">
                <CircleUserIcon class="size-5" />
                <!-- lg:inline, not sm: at md (768-1023) the full desktop nav plus
                     the external-link cluster leaves no room for the name — the
                     username pushed the right cluster ~7px past the viewport
                     (horizontal page scroll, clipped avatar). Icon-only until lg. -->
                <span class="hidden max-w-32 truncate text-sm lg:inline"
                  >{user.username}</span
                >
              </Button>
            {/snippet}
          </DropdownMenu.Trigger>
          <DropdownMenu.Content align="end" class="w-56">
            <DropdownMenu.Label class="flex flex-col gap-1">
              <span class="truncate">{user.username}</span>
              <span class="flex gap-1">
                {#if user.is_admin}<Badge variant="secondary">admin</Badge>{/if}
                {#if !user.is_authorized}
                  <Badge variant="outline">pending authorization</Badge>
                {/if}
              </span>
            </DropdownMenu.Label>
            <DropdownMenu.Separator />
            <DropdownMenu.Item onclick={() => (passwordOpen = true)}>
              <KeyRoundIcon class="size-4" /> Change password
            </DropdownMenu.Item>
            <DropdownMenu.Item onclick={logout}>
              <LogOutIcon class="size-4" /> Log out
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Root>
      {:else}
        <!-- C8: default size (h-8) like the other header controls. -->
        <Button
          variant="outline"
          class="gap-2"
          onclick={() => authDialog.show("login")}
        >
          <LogInIcon class="size-4" /> Log in
        </Button>
      {/if}
    </div>
  </div>
</header>

<Sheet.Root bind:open={mobileOpen}>
  <Sheet.Content side="left" class="w-72">
    <Sheet.Header>
      <Sheet.Title class="flex items-center gap-2 font-heading">
        <img src={logo} alt="" class="size-7 shrink-0 object-contain" />
        CompoGen
      </Sheet.Title>
    </Sheet.Header>
    <nav class="flex flex-col gap-1 px-4" aria-label="Main (mobile)">
      {#each nav as item (item.href)}
        <a
          href={item.href}
          onclick={() => (mobileOpen = false)}
          class="rounded-md px-3 py-2 text-sm font-medium hover:bg-muted {active(
            item.href,
          )
            ? 'bg-muted'
            : ''}"
        >
          {item.label}
        </a>
      {/each}
    </nav>
    <div class="mt-4 flex gap-1 px-4">
      {#each external as link (link.label)}
        {#if link.href}
          <a
            href={link.href}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={link.label}
            class="inline-flex size-8 items-center justify-center rounded-md hover:bg-muted"
          >
            {@render externalIcon(link.icon)}
          </a>
        {:else}
          <span
            aria-disabled="true"
            aria-label="{link.label} (not available yet)"
            class="inline-flex size-8 items-center justify-center text-muted-foreground/40"
          >
            {@render externalIcon(link.icon)}
          </span>
        {/if}
      {/each}
    </div>
  </Sheet.Content>
</Sheet.Root>

<PasswordDialog bind:open={passwordOpen} />
