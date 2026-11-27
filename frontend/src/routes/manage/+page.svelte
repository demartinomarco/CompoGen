<script lang="ts">
  import { enhance } from "$app/forms";
  import type { SubmitFunction } from "@sveltejs/kit";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import * as Table from "$lib/components/ui/table/index.js";
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import * as DropdownMenu from "$lib/components/ui/dropdown-menu/index.js";
  import type { UserPublic } from "$lib/api/schema";
  import EllipsisIcon from "@lucide/svelte/icons/ellipsis";
  import ThumbsUpIcon from "@lucide/svelte/icons/thumbs-up";
  import ThumbsDownIcon from "@lucide/svelte/icons/thumbs-down";
  import { toast } from "svelte-sonner";

  let { data } = $props();

  let passwordUser = $state<UserPublic | null>(null);
  let deleteUser = $state<UserPublic | null>(null);
  let forms: Record<string, HTMLFormElement> = {};

  const pending = $derived(data.users.filter((u) => !u.is_authorized).length);

  /** Shows the action result as a toast and refreshes the table. */
  const notify: SubmitFunction = () => {
    return async ({ result, update }) => {
      if (result.type === "success")
        toast.success(String(result.data?.message ?? "Done."));
      else if (result.type === "failure")
        toast.error(String(result.data?.error ?? "Failed."));
      else if (result.type === "error")
        toast.error(result.error?.message ?? "Failed.");
      passwordUser = null;
      deleteUser = null;
      await update({ reset: true });
    };
  };

  function submit(action: string, user: UserPublic) {
    const form = forms[action];
    (form.elements.namedItem("id") as HTMLInputElement).value = user.id;
    form.requestSubmit();
  }

  function fmt(date: string | null | undefined) {
    return date ? new Date(date).toLocaleString() : "–";
  }
</script>

<svelte:head><title>Manage · CompoGen</title></svelte:head>

<!-- Hidden forms driven by the row menus (progressively enhanced form actions). -->
{#each ["authorize", "revoke", "makeAdmin", "unmakeAdmin"] as action (action)}
  <form
    method="POST"
    action="?/{action}"
    use:enhance={notify}
    bind:this={forms[action]}
    class="hidden"
  >
    <input type="hidden" name="id" />
  </form>
{/each}

<div
  class="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 px-3 py-4 md:px-6"
>
  <h1 class="text-base font-semibold">Manage</h1>
  <Tabs.Root value="users">
    <Tabs.List>
      <Tabs.Trigger value="users">
        Users {#if pending}<Badge variant="secondary" class="ml-1.5"
            >{pending} pending</Badge
          >{/if}
      </Tabs.Trigger>
      <Tabs.Trigger value="feedback"
        >Feedback ({data.feedback.length})</Tabs.Trigger
      >
    </Tabs.List>

    <Tabs.Content value="users" class="mt-3">
      <div class="overflow-x-auto rounded-lg border">
        <Table.Root>
          <Table.Header>
            <Table.Row>
              <Table.Head>Username</Table.Head>
              <Table.Head>Status</Table.Head>
              <Table.Head>Role</Table.Head>
              <Table.Head class="hidden md:table-cell">Created</Table.Head>
              <Table.Head class="hidden md:table-cell">Last login</Table.Head>
              <Table.Head class="text-right">Actions</Table.Head>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {#each data.users as user (user.id)}
              {@const self = user.id === data.me}
              <Table.Row>
                <Table.Cell class="font-medium">
                  {user.username}
                  {#if self}<span class="text-xs text-muted-foreground"
                      >(you)</span
                    >{/if}
                </Table.Cell>
                <Table.Cell>
                  {#if user.is_authorized}
                    <Badge variant="secondary">authorized</Badge>
                  {:else}
                    <Badge variant="outline">pending</Badge>
                  {/if}
                </Table.Cell>
                <Table.Cell>{user.is_admin ? "admin" : "user"}</Table.Cell>
                <Table.Cell class="hidden text-xs md:table-cell"
                  >{fmt(user.created_at)}</Table.Cell
                >
                <Table.Cell class="hidden text-xs md:table-cell"
                  >{fmt(user.last_login)}</Table.Cell
                >
                <Table.Cell class="text-right whitespace-nowrap">
                  {#if !user.is_authorized}
                    <Button
                      size="sm"
                      class="mr-1 h-8"
                      onclick={() => submit("authorize", user)}
                      >Authorize</Button
                    >
                  {/if}
                  <DropdownMenu.Root>
                    <DropdownMenu.Trigger>
                      {#snippet child({ props })}
                        <Button
                          {...props}
                          size="icon"
                          variant="ghost"
                          class="size-8"
                          aria-label="Actions for {user.username}"
                        >
                          <EllipsisIcon class="size-4" />
                        </Button>
                      {/snippet}
                    </DropdownMenu.Trigger>
                    <DropdownMenu.Content align="end">
                      {#if user.is_authorized}
                        <DropdownMenu.Item
                          disabled={self}
                          onclick={() => submit("revoke", user)}
                        >
                          Revoke authorization
                        </DropdownMenu.Item>
                      {:else}
                        <DropdownMenu.Item
                          onclick={() => submit("authorize", user)}
                          >Authorize</DropdownMenu.Item
                        >
                      {/if}
                      {#if user.is_admin}
                        <DropdownMenu.Item
                          disabled={self}
                          onclick={() => submit("unmakeAdmin", user)}
                        >
                          Remove admin rights
                        </DropdownMenu.Item>
                      {:else}
                        <DropdownMenu.Item
                          onclick={() => submit("makeAdmin", user)}
                          >Make admin</DropdownMenu.Item
                        >
                      {/if}
                      <DropdownMenu.Item onclick={() => (passwordUser = user)}
                        >Change password…</DropdownMenu.Item
                      >
                      <DropdownMenu.Separator />
                      <DropdownMenu.Item
                        disabled={self}
                        class="text-destructive"
                        onclick={() => (deleteUser = user)}
                      >
                        Delete…
                      </DropdownMenu.Item>
                    </DropdownMenu.Content>
                  </DropdownMenu.Root>
                </Table.Cell>
              </Table.Row>
            {/each}
          </Table.Body>
        </Table.Root>
      </div>
    </Tabs.Content>

    <Tabs.Content value="feedback" class="mt-3">
      {#if data.feedback.length === 0}
        <p class="text-sm text-muted-foreground">No feedback yet.</p>
      {:else}
        <div class="overflow-x-auto rounded-lg border">
          <Table.Root>
            <Table.Header>
              <Table.Row>
                <Table.Head>Rating</Table.Head>
                <Table.Head>Target</Table.Head>
                <Table.Head>Comment</Table.Head>
                <Table.Head class="hidden md:table-cell">User</Table.Head>
                <Table.Head class="hidden md:table-cell">Date</Table.Head>
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {#each data.feedback as f (f.id)}
                <Table.Row>
                  <Table.Cell>
                    {#if f.rating === "up"}<ThumbsUpIcon
                        class="size-4 text-green-600"
                      />{:else}<ThumbsDownIcon
                        class="size-4 text-red-600"
                      />{/if}
                  </Table.Cell>
                  <Table.Cell class="text-xs">
                    {f.target_type} <span class="font-mono">{f.target_id}</span>
                    {#if !f.linked}<Badge
                        variant="outline"
                        class="ml-1 text-[10px]">unsaved</Badge
                      >{/if}
                  </Table.Cell>
                  <Table.Cell
                    class="max-w-80 truncate text-sm"
                    title={f.comment ?? ""}>{f.comment ?? "–"}</Table.Cell
                  >
                  <Table.Cell class="hidden font-mono text-xs md:table-cell">
                    {data.users.find((u) => u.id === f.user_id)?.username ??
                      f.user_id}
                  </Table.Cell>
                  <Table.Cell class="hidden text-xs md:table-cell"
                    >{fmt(f.created_at)}</Table.Cell
                  >
                </Table.Row>
              {/each}
            </Table.Body>
          </Table.Root>
        </div>
      {/if}
    </Tabs.Content>
  </Tabs.Root>
</div>

<Dialog.Root
  open={Boolean(passwordUser)}
  onOpenChange={(o) => !o && (passwordUser = null)}
>
  <Dialog.Content class="sm:max-w-sm">
    <Dialog.Header>
      <Dialog.Title>Change password of {passwordUser?.username}</Dialog.Title>
      <Dialog.Description
        >The user's other sessions are ended.</Dialog.Description
      >
    </Dialog.Header>
    <form
      method="POST"
      action="?/password"
      use:enhance={notify}
      class="grid gap-3"
    >
      <input type="hidden" name="id" value={passwordUser?.id} />
      <div class="grid gap-1.5">
        <Label for="admin-new-password">New password</Label>
        <Input
          id="admin-new-password"
          name="password"
          type="password"
          autocomplete="new-password"
          minlength={8}
          required
        />
      </div>
      <Dialog.Footer
        ><Button type="submit">Change password</Button></Dialog.Footer
      >
    </form>
  </Dialog.Content>
</Dialog.Root>

<Dialog.Root
  open={Boolean(deleteUser)}
  onOpenChange={(o) => !o && (deleteUser = null)}
>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>Delete {deleteUser?.username}?</Dialog.Title>
      <Dialog.Description
        >Their sessions, saved generations, evaluations and feedback are deleted
        too.</Dialog.Description
      >
    </Dialog.Header>
    <form method="POST" action="?/delete" use:enhance={notify}>
      <input type="hidden" name="id" value={deleteUser?.id} />
      <Dialog.Footer>
        <Button
          type="button"
          variant="outline"
          onclick={() => (deleteUser = null)}>Cancel</Button
        >
        <Button type="submit" variant="destructive">Delete</Button>
      </Dialog.Footer>
    </form>
  </Dialog.Content>
</Dialog.Root>
