import json
from functools import lru_cache
from pathlib import Path
from typing import Any


DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "heritage.json"
REQUIRED_FIELDS = {
    "id",
    "name",
    "lat",
    "lon",
    "is_indoor",
    "opening_hours",
    "visit_mins",
    "crowd_peak_hours",
    "tags",
    "historical_facts",
}


@lru_cache(maxsize=1)
def load_heritage_sites() -> list[dict[str, Any]]:
    """Load and validate the local, curated heritage catalog."""
    records = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("The heritage catalog must be a JSON list.")

    for index, record in enumerate(records):
        missing = REQUIRED_FIELDS.difference(record)
        if missing:
            raise ValueError(
                f"Heritage record {index} is missing fields: {', '.join(sorted(missing))}"
            )
        if not isinstance(record["is_indoor"], bool):
            raise ValueError(f"Heritage record {record['id']} has a non-boolean is_indoor.")
        if not isinstance(record["tags"], list) or not isinstance(
            record["historical_facts"], list
        ):
            raise ValueError(f"Heritage record {record['id']} has invalid list fields.")
    return records


def find_site(name: str) -> dict[str, Any] | None:
    normalized = name.casefold().strip()
    return next(
        (site for site in load_heritage_sites() if site["name"].casefold() == normalized),
        None,
    )
