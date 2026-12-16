"""``GET /v1/items/{item_id}`` variant merge.

The search index — and therefore the item endpoint's default answer — carries
base diagrams only; the item's variant diagrams (rename/shuffle/shuffle_rename/…)
live in the gateway database. ``include_variants`` appends them for callers
that offer them as reference sources (the Evaluate reference picker); without
the parameter the answer is unchanged.
"""
from __future__ import annotations

import httpx

from m5_support import SEARCH, Downstream, make_client
from uml_generator.gateway.models import Dataset, DatasetItemRow, DiagramRow

BASE = {
    "item_id": "lissa_teastore",
    "dataset": "lissa",
    "title": "Web-based online store",
    "specification": "The spec.",
    "diagrams": [{"diagram_id": "v0_base", "content": "@startuml\n[B]\n@enduml"}],
}


def _seed(client) -> None:
    """The gateway database rows the variant merge reads from."""
    gateway = client.app.state.gateway
    with gateway.session() as db:
        db.add(Dataset(name="lissa"))
        db.add(
            DatasetItemRow(
                id="lissa_teastore",
                dataset="lissa",
                name="teastore",
                specification="The spec.",
            )
        )
        db.add(
            DiagramRow(
                item_id="lissa_teastore",
                diagram_id="v0_base",
                version=0,
                tag="base",
                content="@startuml\n[B]\n@enduml",
            )
        )
        db.add(
            DiagramRow(
                item_id="lissa_teastore",
                diagram_id="v0_shuffle_rename",
                version=0,
                tag="shuffle_rename",
                content="@startuml\n[S]\n@enduml",
            )
        )


def test_item_detail_is_base_only_by_default(tmp_path) -> None:
    downstream = Downstream()
    downstream.on("GET", f"{SEARCH}/v1/items/lissa_teastore", BASE)
    client = make_client(tmp_path, downstream)
    _seed(client)
    response = client.get("/v1/items/lissa_teastore")
    assert response.status_code == 200
    assert [d["diagram_id"] for d in response.json()["diagrams"]] == ["v0_base"]


def test_include_variants_appends_the_variant_diagrams(tmp_path) -> None:
    downstream = Downstream()
    downstream.on("GET", f"{SEARCH}/v1/items/lissa_teastore", BASE)
    client = make_client(tmp_path, downstream)
    _seed(client)
    response = client.get(
        "/v1/items/lissa_teastore", params={"include_variants": "true"}
    )
    assert response.status_code == 200
    assert [d["diagram_id"] for d in response.json()["diagrams"]] == [
        "v0_base",
        "v0_shuffle_rename",
    ]
    assert response.json()["diagrams"][1]["content"] == "@startuml\n[S]\n@enduml"


def test_include_variants_passes_a_404_through(tmp_path) -> None:
    downstream = Downstream()
    downstream.on(
        "GET",
        f"{SEARCH}/v1/items/nope",
        lambda _req: httpx.Response(404, json={"detail": "Unknown item 'nope'."}),
    )
    client = make_client(tmp_path, downstream)
    response = client.get("/v1/items/nope", params={"include_variants": "true"})
    assert response.status_code == 404