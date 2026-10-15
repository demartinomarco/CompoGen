from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.storage import dataset_store
from uml_generator.storage.dataset_store import DatasetItem, DiagramReference, get_dataset_store, get_dataset_item
from uml_generator.domains.models import TaskType


def _make_item(dataset_name, item_name, spec, base_diagrams):
    return DatasetItem(
        dataset_name=dataset_name,
        item_name=item_name,
        specification_text=spec,
        diagrams=[
            DiagramReference(content=c, version=i + 1, tag="base")
            for i, c in enumerate(base_diagrams)
        ],
    )


def test_same_input_same_output():
    print("\n=== TEST: determinism ===")

    current = _make_item("ds", "current", "current spec", ["current base"])
    other = _make_item("ds", "other", "other spec", ["base v1", "base v2", "base v3"])
    other2 = _make_item("ds", "other2", "other spec2", ["base v1", "base v2", "base v3"])

    old_store = dataset_store._DATASET_STORE
    try:
        dataset_store._DATASET_STORE = {
            current.make_item_id(): current,
            other.make_item_id(): other,
            other2.make_item_id(): other2,
        }

        selector = StaticFewShotSelector()

        seed = 123

        result1 = selector.select(
            task_type=TaskType.GENERATION,
            dataset_item=current,
            k=1,
            seed=seed,
        )
        result2 = selector.select(
            task_type=TaskType.GENERATION,
            dataset_item=current,
            k=1,
            seed=seed,
        )

        print("Input item:", current.make_item_id())
        print("Seed:", seed)
        print("Result 1:", result1)
        print("Result 2:", result2)

        assert result1 == result2
    finally:
        dataset_store._DATASET_STORE = old_store


def test_sampling_behavior():
    print("\n=== TEST: sampling behavior ===")

    current = _make_item("ds", "current", "current spec", ["current base"])
    other = _make_item("ds", "other", "other spec", ["base v1", "base v2", "base v3"])

    old_store = dataset_store._DATASET_STORE
    try:
        dataset_store._DATASET_STORE = {
            current.make_item_id(): current,
            other.make_item_id(): other,
        }

        selector = StaticFewShotSelector()

        outputs = []

        for seed in range(10):
            result = selector.select(
                task_type=TaskType.GENERATION,
                dataset_item=current,
                k=1,
                seed=seed,
            )

            diagram = result[0].diagram
            outputs.append(diagram)

            print(f"Seed {seed:2d} -> selected diagram: {diagram}")

        print("\nAll outputs:", outputs)

        unique_outputs = set(outputs)
        print("Unique diagrams selected:", unique_outputs)

        assert any(output != "base v1" for output in outputs)
    finally:
        dataset_store._DATASET_STORE = old_storeA
