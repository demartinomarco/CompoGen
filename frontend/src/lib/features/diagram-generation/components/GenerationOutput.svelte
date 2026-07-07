<script lang="ts">
  import type { ChatMessage, GenerationTrace } from "../types";
  import OutputCard from "./OutputCard.svelte";

  let {
    agentic,
    messages = [],
    generationTrace,
    generatedDiagram = $bindable(""),
    isGenerating = false,
    generationError = "",
    streamStatus = "Ready",
    maxIterations = 4,
    scrollKey = 0,
  }: {
    agentic: boolean;
    messages: ChatMessage[];
    generationTrace: GenerationTrace | null;
    generatedDiagram: string;
    isGenerating?: boolean;
    generationError?: string;
    streamStatus?: string;
    maxIterations?: number;
    scrollKey?: number;
  } = $props();
</script>

<div class="h-full min-h-0 w-full overflow-y-auto bg-muted/20 p-3 md:p-4">
  <OutputCard
    {messages}
    {agentic}
    {generationTrace}
    {isGenerating}
    {generationError}
    {streamStatus}
    {maxIterations}
    {scrollKey}
    bind:generatedDiagram
  />
</div>
