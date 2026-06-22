<script lang="ts">
  import SunIcon from "@lucide/svelte/icons/sun";
  import MoonIcon from "@lucide/svelte/icons/moon";
  import Send from "@tabler/icons-svelte/icons/send";

  import { toggleMode } from "mode-watcher";
  import { Button } from "$lib/components/ui/button/index.js";
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import * as Card from "$lib/components/ui/card/index.js";
  import * as Select from "$lib/components/ui/select/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";
  import { Slider } from "$lib/components/ui/slider";
  import { Checkbox } from "$lib/components/ui/checkbox";
  import { Switch } from "$lib/components/ui/switch";
  import vincenzo from "$lib/assets/vincenzo.jpg";
  import type {
    AgenticOutput,
    AgenticStep,
    ToolCall,
    ToolResult,
  } from "$lib/data/agenticExample";
  import { exampleAgenticOutput } from "$lib/data/agenticExample";
  import { Input } from "$lib/components/ui/input";

  const datasetItems = [
    {
      value: "20200105",
      label: "Polimi 20200105",
      group: "Polimi",
      specification:
        "Consider the following problem: in several courses, students are looking for other peers to create study groups or project development teams. Students have specific characteristics (e.g., the study course they are taking, the classes they are attending, a set of time slots they can dedicate to collaborate with others as part of a study group/project) and issue requests concerning study groups or projects related to specific courses or topics (e.g., a student may want to collaborate with others to take the Software Engineering II research project on quantum computing). We aim to develop a software system that supports students in defining their profile and in formulating their requests. The system then performs a matching between issued requests and sends to all interested users those requests that constitute a best match.",
      referenceDiagram: `@startuml
[Web Client] --( Registration_I
[Web Client] --( Login_I
[Web Client] --( Profile_Handling_I
[Web Client] --( Request_Handling_I
[Web Client] --( Matching_Handling_I
[Authenticator Manager] -- Registration_I
[Authenticator Manager] -- Login_I
[Authenticator Manager] --( Getter_Setter_I
[Profile Manager] -- Profile_Handling_I
[Profile Manager] --( Getter_Setter_I
[Request Manager] --( Getter_Setter_I
[Request Manager] -- Request_Handling_I
[Request Manager] -- Matching_Handling_I
[Request Manager] --( Message_Handling_I
[Request Manager] --( Matching_I
[SMTP Server] -- Message_Handling_I
[Matcher] -- Matching_I
[Matcher] --( Getter_Setter_I
[Data Handler] -- Getter_Setter_I
[Data Handler] --( Data_Handling_I
[User Profile] -- Data_Handling_I
[Request] -- Data_Handling_I
@endum`,
    },
    {
      value: "20240312",
      label: "20240312",
      group: "Polimi",
      specification:
        "Create a state machine for an autonomous delivery robot. Include idle, loading, navigating, avoiding obstacles, delivering, and returning states.",
      referenceDiagram:
        "Reference flow: Idle → Loading → Navigating → Delivering → Returning. Obstacle detection can temporarily interrupt navigation.",
    },
    {
      value: "20230111",
      label: "20230111",
      group: "Polimi",
      specification:
        "Model a smart parking system where drivers reserve slots, sensors detect occupancy, and the backend updates availability in real time.",
      referenceDiagram:
        "Reference entities: Driver app, reservation service, parking sensors, payment service, and availability dashboard.",
    },
    {
      value: "bbb",
      label: "bbb",
      group: "Lissa",
      specification:
        "Generate a class diagram for a library management system with books, users, loans, reservations, and penalties.",
      referenceDiagram:
        "Reference relations: Users borrow books through loans; reservations target books; overdue loans create penalties.",
    },
    {
      value: "drone",
      label: "drone",
      group: "Lissa",
      specification:
        "Create a sequence diagram for a drone inspection task. The operator starts the mission, the drone captures images, and the backend analyzes defects.",
      referenceDiagram:
        "Reference sequence: Operator → Mission planner → Drone → Image service → Analysis backend → Report generator.",
    },
    {
      value: "idk",
      label: "idk",
      group: "Lissa",
      specification:
        "Draft a component architecture for a generic IoT monitoring platform with devices, gateways, storage, alerts, and a web dashboard.",
      referenceDiagram:
        "Reference architecture: Devices send data to gateways; gateways publish events; backend stores data and triggers alerts.",
    },
  ];

  const models = [
    { value: "gemma-3-4b", label: "Gemma 3 4B", group: "Gemma 3" },
    { value: "gemma-3-8b", label: "Gemma 3 8B", group: "Gemma 3" },
    { value: "gemma-3-16b", label: "Gemma 3 16B", group: "Gemma 3" },
    { value: "qwen-3-4b", label: "Qwen 3 4B", group: "Qwen 3" },
    { value: "qwen-3-8b", label: "Qwen 3 8B", group: "Qwen 3" },
    { value: "qwen-3-16b", label: "Qwen 3 16B", group: "Qwen 3" },
  ];

  let datasetItem = $state("");
  let selectedModel = $state("gemma-3-4b");
  let informalSpecification = $state("");
  let referenceDiagram = $state("");
  let fewshot = $state(1);
  let grammarPrompting = $state(true);
  let grammarConstrainedDecoding = $state(true);
  let agentic = $state(false);
  let maxIterations = $state(5);

  let agenticOutput = $state<AgenticOutput | null>(exampleAgenticOutput);

  function setAgenticMode(checked: boolean) {
    agentic = checked;

    if (checked) {
      grammarConstrainedDecoding = false;
    }
  }

  function setGrammarConstrainedDecoding(checked: boolean) {
    grammarConstrainedDecoding = checked;

    if (checked) {
      agentic = false;
    }
  }

  function isToolCallContent(
    content: AgenticStep["content"],
  ): content is ToolCall {
    return (
      typeof content === "object" &&
      content !== null &&
      "id" in content &&
      "parameters" in content
    );
  }

  function isToolResultContent(
    content: AgenticStep["content"],
  ): content is ToolResult {
    return (
      typeof content === "object" &&
      content !== null &&
      "callId" in content &&
      "success" in content &&
      "response" in content
    );
  }

  function formatParameterValue(value: unknown): string {
    if (typeof value === "string") {
      return value.replace(/\\n/g, "\n");
    }

    return JSON.stringify(value, null, 2);
  }

  function formatObject(value: unknown): string {
    return JSON.stringify(value, null, 2).replace(/\\n/g, "\n");
  }
  const selectedDatasetLabel = $derived(
    datasetItems.find((item) => item.value === datasetItem)?.label ??
      "Select dataset item",
  );

  const selectedModelLabel = $derived(
    models.find((model) => model.value === selectedModel)?.label ??
      "Select model",
  );

  $effect(() => {
    const item = datasetItems.find((item) => item.value === datasetItem);

    if (!item) return;

    informalSpecification = item.specification;
    referenceDiagram = item.referenceDiagram;
  });
</script>

<div class="mb-4 flex h-screen w-full flex-col gap-6 p-4">
  <Tabs.Root value="generation">
    <div class="mb-2 flex w-full items-center justify-between">
      <Tabs.List>
        <Tabs.Trigger value="generation">Generation</Tabs.Trigger>
        <Tabs.Trigger value="evaluation">Evaluation</Tabs.Trigger>
      </Tabs.List>

      <Button onclick={toggleMode} variant="outline" size="icon">
        <SunIcon
          class="h-[1.2rem] w-[1.2rem] scale-100 rotate-0 !transition-all dark:scale-0 dark:-rotate-90"
        />
        <MoonIcon
          class="absolute h-[1.2rem] w-[1.2rem] scale-0 rotate-90 !transition-all dark:scale-100 dark:rotate-0"
        />
        <span class="sr-only">Toggle theme</span>
      </Button>
    </div>

    <Tabs.Content
      value="generation"
      class="grid items-start gap-4 lg:grid-cols-[2fr_1fr]"
    >
      <div class="grid gap-4">
        <Card.Root>
          <Card.Header>
            <Card.Title>Input</Card.Title>
            <Card.Description>
              Select an item from the dataset, modify it, or write your own
              input from scratch.
            </Card.Description>
          </Card.Header>

          <Card.Content class="grid gap-6">
            <div class="grid gap-3">
              <Label class="font-bold" for="dataset-item">Dataset item</Label>

              <Select.Root
                type="single"
                name="datasetItem"
                bind:value={datasetItem}
              >
                <Select.Trigger id="dataset-item" class="w-min">
                  {selectedDatasetLabel}
                </Select.Trigger>

                <Select.Content>
                  <Select.Group>
                    <Select.Label>Polimi</Select.Label>
                    {#each datasetItems.filter((item) => item.group === "Polimi") as item}
                      <Select.Item value={item.value} label={item.label}>
                        {item.label}
                      </Select.Item>
                    {/each}
                  </Select.Group>

                  <Select.Group>
                    <Select.Label>Lissa</Select.Label>
                    {#each datasetItems.filter((item) => item.group === "Lissa") as item}
                      <Select.Item value={item.value} label={item.label}>
                        {item.label}
                      </Select.Item>
                    {/each}
                  </Select.Group>
                </Select.Content>
              </Select.Root>
            </div>

            <div class="grid gap-3">
              <Label for="informal-specification">Informal specification</Label>
              <Textarea
                id="informal-specification"
                bind:value={informalSpecification}
                class="min-h-36"
                placeholder="Describe the system, behavior, or diagram you want to generate."
              />
            </div>

            <div class="grid gap-3">
              <Label for="reference-diagram">Reference diagram</Label>
              <Textarea
                id="reference-diagram"
                bind:value={referenceDiagram}
                class="min-h-32"
                placeholder="Describe the structure, entities, relationships, or flow of the reference diagram."
              />
            </div>
          </Card.Content>
        </Card.Root>

        <Card.Root>
          <Card.Header>
            <Card.Title>Output</Card.Title>
            <Card.Description
              >Here is the diagram that was generated.</Card.Description
            >
          </Card.Header>

          <Card.Content class="grid gap-6">
            <div class="grid gap-3">
              <Label for="generated-diagram">Generated diagram</Label>
              {#if agentic && agenticOutput}
                <Card.Root>
                  <Card.Header>
                    <Card.Title>Agentic output</Card.Title>
                    <Card.Description>
                      Thinking, tool calls, tool results, and final output in
                      execution order.
                    </Card.Description>
                  </Card.Header>

                  <Card.Content class="grid gap-4">
                    <div class="grid gap-4">
                      {#each agenticOutput.steps as step, index}
                        <div
                          class="rounded-lg border bg-card p-4 text-card-foreground shadow-sm"
                        >
                          <div
                            class="mb-3 flex items-center justify-between gap-3"
                          >
                            <div class="flex items-center gap-2">
                              <span
                                class="rounded-md bg-muted px-2 py-1 font-mono text-xs text-muted-foreground"
                              >
                                {index + 1}
                              </span>

                              <span
                                class="rounded-md border px-2 py-1 text-xs font-medium capitalize"
                              >
                                {step.type.replace("_", " ")}
                              </span>
                            </div>

                            <time
                              class="font-mono text-xs text-muted-foreground"
                            >
                              {new Date(step.timestamp).toLocaleTimeString()}
                            </time>
                          </div>

                          {#if step.type === "thinking" && typeof step.content === "string"}
                            <p class="text-sm leading-relaxed">
                              {step.content}
                            </p>
                          {:else if step.type === "tool_call" && isToolCallContent(step.content)}
                            <div class="grid gap-3">
                              <div>
                                <div class="text-sm font-semibold">
                                  {step.content.name}
                                </div>
                                <div
                                  class="font-mono text-xs text-muted-foreground"
                                >
                                  {step.content.id}
                                </div>
                              </div>

                              <div class="grid gap-2">
                                <div
                                  class="text-xs font-semibold text-muted-foreground"
                                >
                                  Parameters
                                </div>

                                {#each Object.entries(step.content.parameters) as [key, value]}
                                  <div
                                    class="grid gap-1 rounded-md bg-muted p-3"
                                  >
                                    <div
                                      class="font-mono text-xs font-semibold"
                                    >
                                      {key}
                                    </div>

                                    <pre
                                      class="max-h-96 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">{formatParameterValue(
                                        value,
                                      )}</pre>
                                  </div>
                                {/each}
                              </div>
                            </div>
                          {:else if step.type === "tool_result" && isToolResultContent(step.content)}
                            <div class="grid gap-3">
                              <div
                                class="flex items-center justify-between gap-3"
                              >
                                <div>
                                  <div class="text-sm font-semibold">
                                    {step.content.name}
                                  </div>
                                  <div
                                    class="font-mono text-xs text-muted-foreground"
                                  >
                                    Call ID: {step.content.callId}
                                  </div>
                                </div>

                                <span
                                  class={`rounded-md px-2 py-1 text-xs font-medium ${
                                    step.content.success
                                      ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300"
                                      : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300"
                                  }`}
                                >
                                  {step.content.success ? "Success" : "Failed"}
                                </span>
                              </div>

                              <div class="grid gap-2">
                                <div
                                  class="text-xs font-semibold text-muted-foreground"
                                >
                                  Result
                                </div>

                                <pre
                                  class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{formatObject(
                                    step.content.response,
                                  )}</pre>
                              </div>
                            </div>
                          {/if}
                        </div>
                      {/each}

                      <div
                        class="rounded-lg border bg-card p-4 text-card-foreground shadow-sm"
                      >
                        <div
                          class="mb-3 flex items-center justify-between gap-3"
                        >
                          <div class="flex items-center gap-2">
                            <span
                              class="rounded-md bg-muted px-2 py-1 font-mono text-xs text-muted-foreground"
                            >
                              Final
                            </span>

                            <span
                              class="rounded-md border px-2 py-1 text-xs font-medium"
                            >
                              Final output
                            </span>
                          </div>

                          <span class="font-mono text-xs text-muted-foreground">
                            {agenticOutput.duration}ms
                          </span>
                        </div>

                        <pre
                          class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{agenticOutput.finalOutput}</pre>
                      </div>
                    </div>
                  </Card.Content>
                </Card.Root>
              {:else}
                <Textarea
                  id="generated-diagram"
                  bind:value={referenceDiagram}
                  class="min-h-32"
                  placeholder="Describe the structure, entities, relationships, or flow of the reference diagram."
                />
              {/if}
            </div>
          </Card.Content>
        </Card.Root>
      </div>

      <div class="grid gap-4">
        <Card.Root>
          <Card.Header>
            <Card.Title>Settings</Card.Title>
            <Card.Description
              >Choose the settings to use for the generation.</Card.Description
            >
          </Card.Header>

          <Card.Content class="grid gap-6">
            <div class="grid gap-3">
              <Label class="font-bold" for="model">Model</Label>

              <Select.Root
                type="single"
                name="model"
                bind:value={selectedModel}
              >
                <Select.Trigger id="model" class="w-[180px]">
                  {selectedModelLabel}
                </Select.Trigger>

                <Select.Content>
                  <Select.Group>
                    <Select.Label>Gemma 3</Select.Label>
                    {#each models.filter((model) => model.group === "Gemma 3") as model}
                      <Select.Item value={model.value} label={model.label}>
                        {model.label.replace("Gemma 3 ", "")}
                      </Select.Item>
                    {/each}
                  </Select.Group>

                  <Select.Group>
                    <Select.Label>Qwen 3</Select.Label>
                    {#each models.filter((model) => model.group === "Qwen 3") as model}
                      <Select.Item value={model.value} label={model.label}>
                        {model.label.replace("Qwen 3 ", "")}
                      </Select.Item>
                    {/each}
                  </Select.Group>
                </Select.Content>
              </Select.Root>
            </div>

            <div class="grid gap-3">
              <div class="flex items-center justify-between">
                <Label for="fewshot">Few-shot examples</Label>
                <span class="text-sm text-muted-foreground">{fewshot}</span>
              </div>

              <Slider
                id="fewshot"
                type="single"
                bind:value={fewshot}
                min={0}
                max={3}
                step={1}
              />
            </div>

            <div class="flex justify-between">
              <Label for="gp">Grammar prompting</Label>
              <Switch id="gp" bind:checked={grammarPrompting} />
            </div>

            <div class="flex justify-between">
              <Label for="gcd">Grammar constrained decoding</Label>
              <Switch
                id="gcd"
                checked={grammarConstrainedDecoding}
                onCheckedChange={setGrammarConstrainedDecoding}
              />
            </div>

            <div class="flex justify-between">
              <Label for="agentic">Agentic</Label>
              <Switch
                id="agentic"
                checked={agentic}
                onCheckedChange={setAgenticMode}
              />
            </div>

            <div class="grid gap-3">
              <div class="flex items-center justify-between">
                <Label for="max-iterations">Max iterations</Label>
                <Input
                  id="max-iterations"
                  type="number"
                  disabled={!agentic}
                  bind:value={maxIterations}
                  min="1"
                  max="50"
                  class="w-16 rounded border bg-background px-2 py-1 text-right text-sm"
                />
              </div>
            </div>
          </Card.Content>

          <Card.Footer>
            <Button class="w-full p-6">
              <Send class="mr-2 size-4" />
              Generate
            </Button>
          </Card.Footer>
        </Card.Root>
      </div>
    </Tabs.Content>

    <Tabs.Content value="evaluation">
      <Card.Root>
        <Card.Header>
          <Card.Title>Evaluation</Card.Title>
          <Card.Description>
            Compare generated diagrams against references and inspect quality
            metrics.
          </Card.Description>
        </Card.Header>

        <Card.Content class="grid gap-6">
          <div
            class="rounded-md border border-dashed p-6 text-sm text-muted-foreground"
          >
            Evaluation controls and results will go here.
          </div>
        </Card.Content>
      </Card.Root>
    </Tabs.Content>

    <Tabs.Content value="evaluation">
      <Card.Root>
        <Card.Header>
          <Card.Title>Evaluation</Card.Title>
          <Card.Description>
            Compare generated diagrams against references and inspect quality
            metrics.
          </Card.Description>
        </Card.Header>

        <Card.Content class="grid gap-6">
          <div
            class="rounded-md border border-dashed p-6 text-sm text-muted-foreground"
          >
            Evaluation controls and results will go here.
          </div>
        </Card.Content>
      </Card.Root>
    </Tabs.Content>
  </Tabs.Root>
</div>
