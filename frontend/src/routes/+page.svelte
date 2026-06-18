<script lang="ts">
	import SunIcon from '@lucide/svelte/icons/sun';
	import MoonIcon from '@lucide/svelte/icons/moon';
	import Send from '@tabler/icons-svelte/icons/send';

	import { toggleMode } from 'mode-watcher';
	import { Button } from '$lib/components/ui/button/index.js';
	import * as Tabs from '$lib/components/ui/tabs/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Select from '$lib/components/ui/select/index.js';
	import { Label } from '$lib/components/ui/label';
	import { Textarea } from '$lib/components/ui/textarea';
	import { Slider } from '$lib/components/ui/slider';
	import { Checkbox } from '$lib/components/ui/checkbox';
	import { Switch } from '$lib/components/ui/switch';
	import vincenzo from '$lib/assets/vincenzo.jpg';

	const datasetItems = [
		{
			value: '20200105',
			label: 'Polimi 20200105',
			group: 'Polimi',
			specification:
				'Consider the following problem: in several courses, students are looking for other peers to create study groups or project development teams. Students have specific characteristics (e.g., the study course they are taking, the classes they are attending, a set of time slots they can dedicate to collaborate with others as part of a study group/project) and issue requests concerning study groups or projects related to specific courses or topics (e.g., a student may want to collaborate with others to take the Software Engineering II research project on quantum computing). We aim to develop a software system that supports students in defining their profile and in formulating their requests. The system then performs a matching between issued requests and sends to all interested users those requests that constitute a best match.',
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
@endum`
		},
		{
			value: '20240312',
			label: '20240312',
			group: 'Polimi',
			specification:
				'Create a state machine for an autonomous delivery robot. Include idle, loading, navigating, avoiding obstacles, delivering, and returning states.',
			referenceDiagram:
				'Reference flow: Idle → Loading → Navigating → Delivering → Returning. Obstacle detection can temporarily interrupt navigation.'
		},
		{
			value: '20230111',
			label: '20230111',
			group: 'Polimi',
			specification:
				'Model a smart parking system where drivers reserve slots, sensors detect occupancy, and the backend updates availability in real time.',
			referenceDiagram:
				'Reference entities: Driver app, reservation service, parking sensors, payment service, and availability dashboard.'
		},
		{
			value: 'bbb',
			label: 'bbb',
			group: 'Lissa',
			specification:
				'Generate a class diagram for a library management system with books, users, loans, reservations, and penalties.',
			referenceDiagram:
				'Reference relations: Users borrow books through loans; reservations target books; overdue loans create penalties.'
		},
		{
			value: 'drone',
			label: 'drone',
			group: 'Lissa',
			specification:
				'Create a sequence diagram for a drone inspection task. The operator starts the mission, the drone captures images, and the backend analyzes defects.',
			referenceDiagram:
				'Reference sequence: Operator → Mission planner → Drone → Image service → Analysis backend → Report generator.'
		},
		{
			value: 'idk',
			label: 'idk',
			group: 'Lissa',
			specification:
				'Draft a component architecture for a generic IoT monitoring platform with devices, gateways, storage, alerts, and a web dashboard.',
			referenceDiagram:
				'Reference architecture: Devices send data to gateways; gateways publish events; backend stores data and triggers alerts.'
		}
	];

	const models = [
		{ value: 'gemma-3-4b', label: 'Gemma 3 4B', group: 'Gemma 3' },
		{ value: 'gemma-3-8b', label: 'Gemma 3 8B', group: 'Gemma 3' },
		{ value: 'gemma-3-16b', label: 'Gemma 3 16B', group: 'Gemma 3' },
		{ value: 'qwen-3-4b', label: 'Qwen 3 4B', group: 'Qwen 3' },
		{ value: 'qwen-3-8b', label: 'Qwen 3 8B', group: 'Qwen 3' },
		{ value: 'qwen-3-16b', label: 'Qwen 3 16B', group: 'Qwen 3' }
	];

	let datasetItem = $state('');
	let selectedModel = $state('gemma-3-4b');
	let informalSpecification = $state('');
	let referenceDiagram = $state('');
	let fewshot = $state(1);
	let grammarPrompting = $state(true);
	let grammarConstrainedDecoding = $state(true);

	const selectedDatasetLabel = $derived(
		datasetItems.find((item) => item.value === datasetItem)?.label ?? 'Select dataset item'
	);

	const selectedModelLabel = $derived(
		models.find((model) => model.value === selectedModel)?.label ?? 'Select model'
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

		<Tabs.Content value="generation" class="grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
			<div class="grid gap-4">
				<Card.Root>
					<Card.Header>
						<Card.Title>Input</Card.Title>
						<Card.Description>
							Select an item from the dataset, modify it, or write your own input from scratch.
						</Card.Description>
					</Card.Header>

					<Card.Content class="grid gap-6">
						<div class="grid gap-3">
							<Label class="font-bold" for="dataset-item">Dataset item</Label>

							<Select.Root type="single" name="datasetItem" bind:value={datasetItem}>
								<Select.Trigger id="dataset-item" class="w-min">
									{selectedDatasetLabel}
								</Select.Trigger>

								<Select.Content>
									<Select.Group>
										<Select.Label>Polimi</Select.Label>
										{#each datasetItems.filter((item) => item.group === 'Polimi') as item}
											<Select.Item value={item.value} label={item.label}>
												{item.label}
											</Select.Item>
										{/each}
									</Select.Group>

									<Select.Group>
										<Select.Label>Lissa</Select.Label>
										{#each datasetItems.filter((item) => item.group === 'Lissa') as item}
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
						<Card.Description>Here is the diagram that was generated.</Card.Description>
					</Card.Header>

					<Card.Content class="grid gap-6">
						<div class="grid gap-3">
							<Label for="generated-diagram">Generated diagram</Label>
							<Textarea
								id="generated-diagram"
								bind:value={referenceDiagram}
								class="min-h-32"
								placeholder="Describe the structure, entities, relationships, or flow of the reference diagram."
							/>
						</div>
					</Card.Content>
				</Card.Root>
			</div>

			<div class="grid gap-4">
				<Card.Root>
					<Card.Header>
						<Card.Title>Settings</Card.Title>
						<Card.Description>Choose the settings to use for the generation.</Card.Description>
					</Card.Header>

					<Card.Content class="grid gap-6">
						<div class="grid gap-3">
							<Label class="font-bold" for="model">Model</Label>

							<Select.Root type="single" name="model" bind:value={selectedModel}>
								<Select.Trigger id="model" class="w-[180px]">
									{selectedModelLabel}
								</Select.Trigger>

								<Select.Content>
									<Select.Group>
										<Select.Label>Gemma 3</Select.Label>
										{#each models.filter((model) => model.group === 'Gemma 3') as model}
											<Select.Item value={model.value} label={model.label}>
												{model.label.replace('Gemma 3 ', '')}
											</Select.Item>
										{/each}
									</Select.Group>

									<Select.Group>
										<Select.Label>Qwen 3</Select.Label>
										{#each models.filter((model) => model.group === 'Qwen 3') as model}
											<Select.Item value={model.value} label={model.label}>
												{model.label.replace('Qwen 3 ', '')}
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

							<Slider id="fewshot" type="single" bind:value={fewshot} min={0} max={3} step={1} />
						</div>

						<div class="flex justify-between">
							<Label for="gp">Grammar prompting</Label>
							<Switch id="gp" bind:value={grammarPrompting} />
						</div>

						<div class="flex justify-between">
							<Label for="gcd" disabled={true}>Grammar constrained decoding</Label>
							<Switch id="gcd" bind:value={grammarConstrainedDecoding} disabled={true} />
						</div>
					</Card.Content>

					<Card.Footer>
						<Button class="w-full p-6">
							<Send class="mr-2 size-4" />
							Generate
						</Button>
					</Card.Footer>
				</Card.Root>

				<Card.Root>
					<Card.Header>
						<Card.Title>Acknowledgments</Card.Title>
						<Card.Description
							>Special thanks to <b>grande capo</b> for being the best advisor.</Card.Description
						>
					</Card.Header>

					<Card.Content class="grid gap-6">
						<img src={vincenzo} alt="test" class="h-130 w-full rounded-md object-cover" />
					</Card.Content>
				</Card.Root>
			</div>
		</Tabs.Content>

		<Tabs.Content value="evaluation">
			<Card.Root>
				<Card.Header>
					<Card.Title>Evaluation</Card.Title>
					<Card.Description>
						Compare generated diagrams against references and inspect quality metrics.
					</Card.Description>
				</Card.Header>

				<Card.Content class="grid gap-6">
					<div class="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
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
						Compare generated diagrams against references and inspect quality metrics.
					</Card.Description>
				</Card.Header>

				<Card.Content class="grid gap-6">
					<div class="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
						Evaluation controls and results will go here.
					</div>
				</Card.Content>
			</Card.Root>
		</Tabs.Content>
	</Tabs.Root>
</div>
