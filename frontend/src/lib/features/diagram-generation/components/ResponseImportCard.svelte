<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import { Button } from "$lib/components/ui/button";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";
  import type { GenerateDiagramResponse } from "../types";
  import { parseGenerateDiagramResponseText } from "../utils/agentic-output";
  import defaultResponse from "$lib/data/default-response.json";
  let {
    isGenerating = false,
    onImportResponse,
  }: {
    isGenerating?: boolean;
    onImportResponse: (response: GenerateDiagramResponse) => void;
  } = $props();

  let responseText = $state(JSON.stringify(defaultResponse, null, 2));
  let importError = $state("");
  let importedFileName = $state("");

  function importResponseFromText() {
    importError = "";

    try {
      onImportResponse(parseGenerateDiagramResponseText(responseText));
    } catch (error) {
      importError =
        error instanceof Error ? error.message : "Could not import response.";
    }
  }

  async function handleFileChange(event: Event) {
    importError = "";

    const input = event.currentTarget as HTMLInputElement;
    const file = input.files?.[0];

    if (!file) return;

    importedFileName = file.name;

    try {
      responseText = await file.text();
      onImportResponse(parseGenerateDiagramResponseText(responseText));
    } catch (error) {
      importError =
        error instanceof Error
          ? error.message
          : "Could not import response file.";
    } finally {
      input.value = "";
    }
  }
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Import response</Card.Title>
    <Card.Description>
      Paste a JSON response or upload a .json/.txt file to visualize its agentic
      trace.
    </Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-4">
    <div class="grid gap-3">
      <Label for="response-json">Response JSON</Label>

      <Textarea
        id="response-json"
        bind:value={responseText}
        class="min-h-40 font-mono text-xs"
        placeholder="Paste your JSON here."
        disabled={isGenerating}
      />
    </div>

    <div class="grid gap-2">
      <Label for="response-file">Response file</Label>

      <input
        id="response-file"
        type="file"
        accept=".json,.txt,application/json,text/plain"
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
      onclick={importResponseFromText}
    >
      Visualize response
    </Button>
  </Card.Content>
</Card.Root>
