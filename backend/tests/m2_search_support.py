"""Shared fixtures of the M2 search tests: a small synthetic dataset and an in-memory index."""
from __future__ import annotations

from pathlib import Path

from uml_generator.search.embedding import HashingEmbedder
from uml_generator.search.indexer import build_index
from uml_generator.search.memory_backend import InMemoryBackend
from uml_generator.search.service import SearchService
from uml_generator.search.structural import StructuralReranker, StructuralSettings
from uml_generator.storage.dataset_store import DatasetItem, DiagramReference

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = BACKEND_ROOT / "resources" / "data"

SHOP = """@startuml
[Web Shop] --( Catalog_I
[Web Shop] --( Payment_I
[Catalog Manager] -- Catalog_I
[Payment Gateway] -- Payment_I
[Catalog Manager] --( Storage_I
[Database] -- Storage_I
@enduml"""

LIBRARY = """@startuml
[Library App] --( Loan_I
[Loan Manager] -- Loan_I
[Loan Manager] --( Storage_I
[Database] -- Storage_I
@enduml"""

LIBRARY_ALT = """@startuml
[Library App] --( Book_Search_I
[Search Service] -- Book_Search_I
[Search Service] --( Book_Data_I
[Book Store] -- Book_Data_I
@enduml"""

CLINIC = """@startuml
[Patient App] --( Appointment_I
[Appointment Scheduler] -- Appointment_I
[Appointment Scheduler] --( Notification_I
[Mailer] -- Notification_I
@enduml"""


def diagram(content: str, version: int, tag: str = "base") -> DiagramReference:
    return DiagramReference(content=content, version=version, tag=tag)


def make_items(extra: int = 0) -> list[DatasetItem]:
    """Four hand-made items in two datasets (``alpha``, ``beta``) plus ``extra`` filler items in ``gamma``."""
    items = [
        DatasetItem("alpha", "shop", "We want to build an application, ShopMaster, an online shop. Customers browse "
                    "the product catalog and pay with a payment gateway.\nOrders are stored in a database.",
                    [diagram(SHOP, 0), diagram(SHOP.replace("Web Shop", "Shop Front"), 0, "rename")]),
        DatasetItem("alpha", "library", "The application is a web-based library platform designed to lend books. "
                    "Members borrow books and return loans. Librarians search the book catalog.",
                    [diagram(LIBRARY, 0), diagram(LIBRARY_ALT, 1), diagram(LIBRARY, 1, "shuffle")]),
        DatasetItem("beta", "clinic", "Consider the following problem: a clinic schedules patient appointments. "
                    "Patients book appointments and receive notifications by mail.",
                    [diagram(CLINIC, 0)]),
        DatasetItem("beta", "bookshop", "A bookshop sells books online. Customers pay for books with a payment "
                    "gateway and the shop keeps a catalog of books.",
                    [diagram(SHOP.replace("Web Shop", "Book Shop"), 0)]),
    ]
    for i in range(extra):
        items.append(
            DatasetItem("gamma", f"filler{i:02d}", f"Filler system number {i} manages generic records and reports.",
                        [diagram(CLINIC.replace("Mailer", f"Mailer {i}"), 0)])
        )
    return items


def make_service(items: list[DatasetItem] | None = None, **structural) -> SearchService:
    backend = InMemoryBackend()
    build_index(backend, HashingEmbedder(), items=items if items is not None else make_items())
    settings = StructuralSettings(**{"workers": 0, "steps": 30, "timeout_s": 60.0, **structural})
    return SearchService(backend, embedder_factory=lambda _m: HashingEmbedder(), structural=StructuralReranker(settings))
