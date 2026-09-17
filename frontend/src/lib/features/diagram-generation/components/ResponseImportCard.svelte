<script lang="ts">
  /**
   * @component
   * Provides a user interface for importing diagram generation stream logs,
   * either via direct text input or by uploading a log file.
   *
   * @prop {boolean} [isGenerating=false] - Indicates if a generation process is currently active, potentially disabling import.
   * @prop {(events: GenerationStreamEvent[]) => void} onImportStreamLog - Callback function invoked when a stream log is successfully parsed and imported.
   */
  import { Button } from "$lib/components/ui/button";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";
  import type { GenerationStreamEvent } from "../types";
  import { parseGenerationStreamLogText } from "../utils/generation-stream";
  import CollapsibleCard from "./CollapsibleCard.svelte";

  let {
    isGenerating = false,
    onImportStreamLog,
  }: {
    isGenerating?: boolean;
    onImportStreamLog: (events: GenerationStreamEvent[]) => void;
  } = $props();

  /** Text content of the stream log for manual input. */
  let streamLogText = $state("");
  /** Error message to display when import fails. */
  let importError = $state("");
  /** Name of the file selected for import. */
  let importedFileName = $state("");

  /**
   * Parses the current stream log text and triggers the import callback.
   */
  function importStreamLogFromText() {
    importError = "";

    try {
      onImportStreamLog(parseGenerationStreamLogText(streamLogText));
    } catch (error) {
      importError =
        error instanceof Error ? error.message : "Could not import stream log.";
    }
  }

  /**
   * Handles the file input change event, reads the file content, and imports it.
   * @param event - The change event from the file input element.
   */
  async function handleFileChange(event: Event) {
    importError = "";

    const input = event.currentTarget as HTMLInputElement;
    const file = input.files?.[0];

    if (!file) return;

    importedFileName = file.name;

    try {
      streamLogText = await file.text();
      onImportStreamLog(parseGenerationStreamLogText(streamLogText));
    } catch (error) {
      importError =
        error instanceof Error
          ? error.message
          : "Could not import stream log file.";
    } finally {
      input.value = "";
    }
  }
</script>

<CollapsibleCard
  title="Import Response Log"
  description="Import a previously saved generation stream log to restore the diagram state."
>
  <div class="grid gap-4">
    <div class="grid gap-2">
      <Label for="stream-log-text">Stream Log Text</Label>
      <Textarea
        id="stream-log-text"
        bind:value={streamLogText}
        placeholder="Paste the stream log text here..."
        disabled={isGenerating}
        rows={10}
      />
      <Button
        variant="outline"
        size="sm"
        onclick={importStreamLogFromText}
        disabled={isGenerating || !streamLogText}
      >
        Import from Text
      </Button>
    </div>

    <div class="grid gap-2">
      <Label for="stream-log-file">Stream Log File</Label>
      <div class="flex items-center gap-2">
        <input
          id="stream-log-file"
          type="file"
          accept=".txt,.log"
          onchange={handleFileChange}
          disabled={isGenerating}
          class="sr-only"
        />
        <Button
          variant="outline"
          size="sm"
          onclick={() => document.getElementById("stream-log-file")?.dispatchEvent(new Event("click"))}
          disabled={isGenerating}
        >
          Select File
        </Button>
        {#if importedFileName}
          <span class="text-sm text-muted-foreground">{importedFileName}</span>
        {/if}
      </div>
    </div>

    {#if importError}
      <div
        class="p-3 text-sm text-destructive bg-destructive/10 rounded-md border border-destructive/20"
        role="alert"
      >
        {importError}
      </div>
    {/if}
  </div>
</CollapsibleCard>
