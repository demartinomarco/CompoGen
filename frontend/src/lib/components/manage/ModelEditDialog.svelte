<script lang="ts">
  import { enhance } from "$app/forms";
  import type { SubmitFunction } from "@sveltejs/kit";
  import { toast } from "svelte-sonner";
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Checkbox } from "$lib/components/ui/checkbox/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import type { ModelCapabilities } from "$lib/api/schema";
  import { modelDisplayName } from "$lib/config/constraints";

  let { model = $bindable(null) }: { model: ModelCapabilities | null } =
    $props();

  // The dialog content root, focused on open instead of the first input: a focused
  // input wears a focus ring that makes its box look taller than its neighbour, so
  // auto-focusing one field made the two name inputs look like different heights.
  let contentRef = $state<HTMLElement | null>(null);

  // The dialog edits every editable field at once (the action sends them all;
  // keys it omits would keep their current value). The bits-ui checkboxes are
  // buttons, so each is mirrored by a hidden input the form serializes.
  let displayName = $state("");
  let name = $state("");
  let group = $state("");
  let context = $state("");
  let quantization = $state("");
  let notes = $state("");
  let flags = $state({
    system: false,
    thinking: false,
    tools: false,
    gcd: false,
  });
  let formats = $state({ chat: false, text: false });

  const capabilityFields = [
    { field: "supports_system_prompt", key: "system", label: "System prompt" },
    { field: "supports_thinking", key: "thinking", label: "Thinking" },
    { field: "supports_tools", key: "tools", label: "Tool calls" },
    { field: "supports_gcd", key: "gcd", label: "Grammar decoding" },
  ] as const;
  const formatOptions = ["chat", "text"] as const;

  $effect(() => {
    const m = model;
    if (!m) return;
    displayName = m.display_name ?? "";
    name = m.name;
    group = m.group;
    context = m.context_size != null ? String(m.context_size) : "";
    quantization = m.quantization ?? "";
    notes = m.notes ?? "";
    flags = {
      system: m.supports_system_prompt === true,
      thinking: m.supports_thinking === true,
      tools: m.supports_tools === true,
      gcd: m.supports_gcd === true,
    };
    formats = {
      chat: (m.prompt_formats ?? []).includes("chat"),
      text: (m.prompt_formats ?? []).includes("text"),
    };
  });

  /** Toasts the result, closes the dialog and reloads the table. */
  const notify: SubmitFunction = () => {
    return async ({ result, update }) => {
      if (result.type === "success")
        toast.success(String(result.data?.message ?? "Done."));
      else if (result.type === "failure")
        toast.error(String(result.data?.error ?? "Failed."));
      else if (result.type === "error")
        toast.error(result.error?.message ?? "Failed.");
      if (result.type !== "failure") model = null;
      await update({ reset: true });
    };
  };
</script>

<Dialog.Root open={model !== null} onOpenChange={(o) => !o && (model = null)}>
  <Dialog.Content
    class="sm:max-w-lg"
    bind:ref={contentRef}
    tabindex={-1}
    onOpenAutoFocus={(event) => {
      event.preventDefault();
      requestAnimationFrame(() => contentRef?.focus());
    }}
  >
    <Dialog.Header>
      <Dialog.Title>
        {model ? `Edit ${modelDisplayName(model)}` : "Edit model"}
      </Dialog.Title>
      <Dialog.Description>
        {#if model}
          <span class="font-mono text-xs">{model.model}</span> ·
          {model.model_host} · group “{model.group}”
        {/if}
      </Dialog.Description>
    </Dialog.Header>
    {#if model}
      {@const m = model}
      <form
        method="POST"
        action="?/modelUpdate"
        use:enhance={notify}
        class="grid gap-4"
      >
        <input type="hidden" name="model" value={m.model} />
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="grid gap-1.5">
            <Label for="model-display-name">Display name</Label>
            <Input
              id="model-display-name"
              name="display_name"
              bind:value={displayName}
              placeholder={m.name}
              maxlength={80}
            />
            <p class="text-xs text-muted-foreground">
              Short label for the pickers; empty uses the catalog name.
            </p>
          </div>
          <div class="grid gap-1.5">
            <Label for="model-name">Catalog name</Label>
            <Input id="model-name" name="name" bind:value={name} />
            <p class="text-xs text-muted-foreground">
              Empty derives it from the model id.
            </p>
          </div>
        </div>
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="grid gap-1.5">
            <Label for="model-group">Group</Label>
            <Input id="model-group" name="group" bind:value={group} />
            <p class="text-xs text-muted-foreground">
              Picker grouping; empty derives it from the id.
            </p>
          </div>
          <div class="grid gap-1.5">
            <Label for="model-context">Context size (tokens)</Label>
            <Input
              id="model-context"
              name="context_size"
              type="number"
              min={1}
              step={1}
              bind:value={context}
              placeholder="unknown"
            />
            <p class="text-xs text-muted-foreground">
              Empty means unknown (the probe fills it in).
            </p>
          </div>
        </div>
        <div class="grid gap-1.5">
          <Label for="model-quantization">Quantization</Label>
          <Input
            id="model-quantization"
            name="quantization"
            bind:value={quantization}
            placeholder="e.g. Q4_K_XL"
            maxlength={80}
          />
          <p class="text-xs text-muted-foreground">
            Quantization of the served weights; stored in the catalog for the
            model info page.
          </p>
        </div>
        <div class="grid gap-1.5">
          <span class="text-xs font-medium">Capabilities</span>
          <div class="grid gap-2 sm:grid-cols-2">
            {#each capabilityFields as { field, key, label } (field)}
              <div class="flex items-center gap-2">
                <input
                  type="hidden"
                  name={field}
                  value={flags[key] ? "true" : "false"}
                />
                <Checkbox
                  id="model-{key}"
                  checked={flags[key]}
                  onCheckedChange={(c) => (flags[key] = c === true)}
                />
                <Label for="model-{key}" class="font-normal">{label}</Label>
              </div>
            {/each}
          </div>
        </div>
        {#if m.embedding}
          <p class="text-xs text-muted-foreground">
            Embedding model — prompt formats do not apply.
          </p>
        {:else}
          <!-- The sentinel tells the action the dialog showed the format checkboxes,
               so an empty selection is an explicit "none" (the backend rejects it
               for a generation model) instead of "keep the current formats". -->
          <input type="hidden" name="has_formats" value="true" />
          <div class="grid gap-1.5">
            <span class="text-xs font-medium">Prompt formats</span>
            <div class="flex items-center gap-4">
              {#each formatOptions as fmt (fmt)}
                {#if formats[fmt]}
                  <input type="hidden" name="prompt_formats" value={fmt} />
                {/if}
                <div class="flex items-center gap-2">
                  <Checkbox
                    id="model-fmt-{fmt}"
                    checked={formats[fmt]}
                    onCheckedChange={(c) => (formats[fmt] = c === true)}
                  />
                  <Label for="model-fmt-{fmt}" class="font-normal capitalize"
                    >{fmt}</Label
                  >
                </div>
              {/each}
            </div>
            <p class="text-xs text-muted-foreground">
              At least one format is required for a generation model.
            </p>
          </div>
        {/if}
        <div class="grid gap-1.5">
          <Label for="model-notes">Notes</Label>
          <Textarea
            id="model-notes"
            name="notes"
            bind:value={notes}
            rows={2}
            placeholder="Shown nowhere; for the catalog file only."
          />
        </div>
        <Dialog.Footer>
          <Button type="button" variant="outline" onclick={() => (model = null)}
            >Cancel</Button
          >
          <Button type="submit">Save changes</Button>
        </Dialog.Footer>
      </form>
    {/if}
  </Dialog.Content>
</Dialog.Root>
