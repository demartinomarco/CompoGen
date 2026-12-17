<script lang="ts">
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { api, unwrap } from "$lib/api/client";
  import type { GenerationRecord, GenerationSummary } from "$lib/api/schema";
  import { toast } from "svelte-sonner";

  /** Saves a generation (full record: resolved config, trace, examples) under an LLM-suggested name. */
  let {
    open = $bindable(false),
    record,
    onsaved,
  }: {
    open?: boolean;
    record: GenerationRecord | null;
    onsaved?: (summary: GenerationSummary) => void;
  } = $props();

  let name = $state("");
  let suggesting = $state(false);
  let saving = $state(false);
  let error = $state("");

  $effect(() => {
    if (!open || !record) return;
    error = "";
    name = "";
    suggesting = true;
    const spec = record.config.specification;
    api
      .POST("/v1/generations/suggest-name", {
        body: { specification: spec, model: record.config.model },
      })
      .then((r) => {
        if (r.data?.name && !name) name = r.data.name;
      })
      .catch(() => null)
      .finally(() => (suggesting = false));
  });

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (!record) return;
    saving = true;
    error = "";
    try {
      const summary = unwrap(
        await api.POST("/v1/generations", {
          body: { name: name.trim(), record },
        }),
      );
      toast.success(`Saved “${summary.name}”`);
      onsaved?.(summary);
      open = false;
    } catch (e) {
      error = (e as Error).message;
    } finally {
      saving = false;
    }
  }
</script>

<Dialog.Root bind:open>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>Save generation</Dialog.Title>
      <Dialog.Description>
        Stores the specification, the diagram, the resolved configuration and
        the full trace (including the example ids) for reproducibility.
      </Dialog.Description>
    </Dialog.Header>
    <form class="grid gap-3" onsubmit={save}>
      <div class="grid gap-1.5">
        <Label for="save-name">Name</Label>
        <Input
          id="save-name"
          bind:value={name}
          required
          maxlength={200}
          placeholder={suggesting ? "Suggesting a name…" : "Name"}
        />
      </div>
      {#if error}<p class="text-sm text-destructive" role="alert">
          {error}
        </p>{/if}
      <Dialog.Footer>
        <Button type="submit" disabled={saving || !name.trim()}>Save</Button>
      </Dialog.Footer>
    </form>
  </Dialog.Content>
</Dialog.Root>
