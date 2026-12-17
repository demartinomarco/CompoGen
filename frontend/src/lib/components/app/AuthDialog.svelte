<script lang="ts">
  import { invalidateAll } from "$app/navigation";
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";
  import { errorDetail } from "$lib/api/errors";
  import type { SessionInfo } from "$lib/api/schema";
  import { toast } from "svelte-sonner";

  let { mock = false }: { mock?: boolean } = $props();

  let username = $state("");
  let password = $state("");
  let confirm = $state("");
  let busy = $state(false);
  let error = $state("");
  let registered = $state(false);

  $effect(() => {
    if (authDialog.open) {
      error = "";
      registered = false;
    }
  });

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    error = "";
    if (authDialog.mode === "register" && password !== confirm) {
      error = "The passwords do not match.";
      return;
    }
    busy = true;
    try {
      const path =
        authDialog.mode === "login"
          ? "/api/v1/auth/login"
          : "/api/v1/auth/register";
      const response = await fetch(path, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ username: username.trim(), password }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        error =
          response.status === 401
            ? "Invalid username or password."
            : errorDetail(body, `Request failed (${response.status}).`);
        return;
      }
      if (authDialog.mode === "register") {
        registered = true;
        authDialog.mode = "login";
        confirm = "";
        password = "";
        return;
      }
      const session = body as SessionInfo;
      toast.success(`Welcome, ${session.user?.username ?? username}`);
      if (session.user && !session.user.is_authorized) {
        toast.info(
          "Your account is waiting for authorization: you can't save yet.",
        );
      }
      password = "";
      authDialog.open = false;
      await invalidateAll();
    } finally {
      busy = false;
    }
  }
</script>

<Dialog.Root bind:open={authDialog.open}>
  <Dialog.Content class="sm:max-w-sm">
    <Dialog.Header>
      <Dialog.Title
        >{authDialog.mode === "login"
          ? "Log in"
          : "Create an account"}</Dialog.Title
      >
      <Dialog.Description>
        {authDialog.reason ??
          "Logged-in users can save diagrams and evaluations and give feedback."}
      </Dialog.Description>
    </Dialog.Header>
    <Tabs.Root
      value={authDialog.mode}
      onValueChange={(v) => {
        authDialog.mode = v as "login" | "register";
        error = "";
      }}
    >
      <Tabs.List class="grid w-full grid-cols-2">
        <Tabs.Trigger value="login">Log in</Tabs.Trigger>
        <Tabs.Trigger value="register">Register</Tabs.Trigger>
      </Tabs.List>
    </Tabs.Root>
    {#if registered}
      <Alert.Root>
        <Alert.Title>Account created</Alert.Title>
        <Alert.Description>
          An administrator must authorize it before you can save. You can log in
          meanwhile.
        </Alert.Description>
      </Alert.Root>
    {/if}
    <form class="grid gap-3" onsubmit={submit}>
      <div class="grid gap-1.5">
        <Label for="auth-username">Username</Label>
        <Input
          id="auth-username"
          autocomplete="username"
          required
          bind:value={username}
        />
      </div>
      <div class="grid gap-1.5">
        <Label for="auth-password">Password</Label>
        <Input
          id="auth-password"
          type="password"
          autocomplete={authDialog.mode === "login"
            ? "current-password"
            : "new-password"}
          required
          bind:value={password}
        />
      </div>
      {#if authDialog.mode === "register"}
        <div class="grid gap-1.5">
          <Label for="auth-confirm">Confirm password</Label>
          <Input
            id="auth-confirm"
            type="password"
            autocomplete="new-password"
            required
            bind:value={confirm}
          />
        </div>
      {/if}
      {#if error}
        <p class="text-sm text-destructive" role="alert">{error}</p>
      {/if}
      <Button type="submit" disabled={busy}>
        {authDialog.mode === "login" ? "Log in" : "Register"}
      </Button>
      {#if mock}
        <p class="text-xs text-muted-foreground">
          Mock accounts: <code>admin/admin</code>, <code>user/user</code>,
          <code>pending/pending</code>.
        </p>
      {/if}
    </form>
  </Dialog.Content>
</Dialog.Root>
