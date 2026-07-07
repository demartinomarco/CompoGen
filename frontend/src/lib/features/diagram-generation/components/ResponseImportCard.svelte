<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import { Button } from "$lib/components/ui/button";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";
  import type { GenerationStreamEvent } from "../types";
  import { parseGenerationStreamLogText } from "../utils/generation-stream";

  let {
    isGenerating = false,
    onImportStreamLog,
  }: {
    isGenerating?: boolean;
    onImportStreamLog: (events: GenerationStreamEvent[]) => void;
  } = $props();

  let streamLogText = $state("");
  let importError = $state("");
  let importedFileName = $state("");

  function importStreamLogFromText() {
    importError = "";

    try {
      onImportStreamLog(parseGenerationStreamLogText(streamLogText));
    } catch (error) {
      importError =
        error instanceof Error ? error.message : "Could not import stream log.";
    }
  }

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

<Card.Root>
  <Card.Header>
    <Card.Title>Import stream log</Card.Title>
    <Card.Description>
      Paste an NDJSON stream log or upload a .ndjson/.json/.txt file to replay
      backend test output in the UI.
    </Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-4">
    <div class="grid gap-3">
      <Label for="stream-log">Stream log</Label>

      <Textarea
        id="stream-log"
        bind:value={streamLogText}
        class="min-h-40 font-mono text-xs"
        placeholder={'{"type":"messages","data":{"messages":[]}}\n{"type":"output","data":{"kind":"result","content":"@startuml\\n@enduml"}}'}
        disabled={isGenerating}
      />
    </div>

    <div class="grid gap-2">
      <Label for="stream-log-file">Stream log file</Label>

      <input
        id="stream-log-file"
        type="file"
        accept=".ndjson,.json,.txt,application/x-ndjson,application/json,text/plain"
        class="text-sm"
        disabled={isGenerating}
        onchange={handleFileChange}
      />

      {#if importedFileName}
        <p class="text-xs text-muted-foreground">
          Loaded {importedFileName}
        </p>
      {/if}
    </div>

    {#if importError}
      <p class="text-sm text-destructive">{importError}</p>
    {/if}

    <Button
      type="button"
      variant="secondary"
      disabled={isGenerating}
      onclick={importStreamLogFromText}
    >
      Replay stream log
    </Button>
  </Card.Content>
</Card.Root>
