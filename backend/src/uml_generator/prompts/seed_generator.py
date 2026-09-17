"""Provides utilities for generating sampling seeds for UML generation.

This module contains logic to create deterministic seeds based on root seeds
and dataset items to ensure reproducible sampling.
"""
import hashlib

from uml_generator.storage.dataset_store import DatasetItem


def make_sampling_seed(
    *,
    root_seed: int,
    dataset_item: DatasetItem,
    k: int,
) -> int:
    """Generates a deterministic sampling seed.

    The sampling seed depends only on the root seed, the sample size k,
    the dataset name, and the dataset item name.

    Args:
        root_seed: The base seed used for random number generation.
        dataset_item: The dataset item for which the seed is generated.
        k: The number of samples to be drawn.

    Returns:
        A 64-bit integer seed derived from the input parameters.
    """
    seed_material = (
        f"{root_seed}|{k}|{dataset_item.dataset_name}|{dataset_item.item_name}"
    )
    digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)
