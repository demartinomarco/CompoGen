import hashlib

from uml_generator.storage.dataset_store import DatasetItem


def make_sampling_seed(
    *,
    root_seed: int,
    dataset_item: DatasetItem,
    k: int,
) -> int:
    """The sampling seed depends only on:
    - the root seed
    - k
    - dataset_item.dataset_name
    - dataset_item.dataset_item_name
    """
    seed_material = (
        f"{root_seed}|{k}|{dataset_item.dataset_name}|{dataset_item.item_name}"
    )
    digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)
