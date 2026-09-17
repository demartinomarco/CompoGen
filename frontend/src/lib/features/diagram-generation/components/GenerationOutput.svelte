<script lang="ts">
  /**
   * @component
   * Displays the output of the diagram generation process, providing a wrapper 
   * around the detailed OutputCard to manage layout and scrolling.
   *
   * @prop {boolean} agentic - Whether to enable agentic generation features and visualization.
   * @prop {ChatMessage[]} messages - The collection of chat messages exchanged during the session.
   * @prop {GenerationTrace | null} generationTrace - The trace of the agent's reasoning and tool usage.
   * @prop {string} [generatedDiagram] - The resulting PlantUML code. Bindable to allow updates from child components.
   * @prop {boolean} [isGenerating=false] - Indicates if the backend is currently streaming a generation.
   * @prop {string} [generationError=""] - Error message to display if the generation process fails.
   * @prop {string} [streamStatus="Ready"] - Human-readable status of the current streaming state.
   * @prop {number} [maxIterations=4] - Maximum number of iterations allowed for agentic generation.
   * @prop {number} [scrollKey=0] - A key used to trigger automatic scrolling to the bottom of the output.
   */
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

<div class="h-full min-h-0 w-full overflow-y-auto md:bg-muted/20 md:p-4">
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
