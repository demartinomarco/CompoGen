<script lang="ts">
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { api, unwrap } from "$lib/api/client";
  import { toast } from "svelte-sonner";

  let { open = $bindable(false) }: { open?: boolean } = $props();

  let current = $state("");
  let next = $state("");
  let error = $state("");
  let busy = $state(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = "";
    try {
      unwrap(
        await api.POST("/v1/auth/password", {
          body: { current_password: current, new_password: next },
        }),
      );
      toast.success("Password changed");
      current = next = "";
      open = false;
    } catch (e) {
      error = (e as Error).message;
    } finally {
      busy = false;
    }
  }
</script>

<Dialog.Root bind:open>
  <Dialog.Content class="sm:max-w-sm">
    <Dialog.Header>
      <Dialog.Title>Change password</Dialog.Title>
    </Dialog.Header>
    <form class="grid gap-3" onsubmit={submit}>
      <div class="grid gap-1.5">
        <Label for="pw-current">Current password</Label>
        <Input
          id="pw-current"
          type="password"
          autocomplete="current-password"
          required
          bind:value={current}
        />
      </div>
      <div class="grid gap-1.5">
        <Label for="pw-new">New password</Label>
        <Input
          id="pw-new"
          type="password"
          autocomplete="new-password"
          required
          bind:value={next}
        />
      </div>
      {#if error}<p class="text-sm text-destructive" role="alert">
          {error}
        </p>{/if}
      <Button type="submit" disabled={busy}>Change password</Button>
    </form>
  </Dialog.Content>
</Dialog.Root>
