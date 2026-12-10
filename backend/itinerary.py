
from typing import Any, Mapping

from backend.rules_engine import LiveContext, apply_live_rules
from services.gemini_service import GeminiServiceError, generate_text


def plan_trip(city: str, days: int, interests: list[str], language: str) -> str:
    prompt = f"""
    You are an Indian heritage travel planner.

    Destination: {city}
    Duration: {days} days
    Interests: {interests}
    Language: {language}

    Create a practical day-by-day itinerary.

    Include:
    - Morning activities
    - Afternoon activities
    - Evening activities
    - Historical attractions
    - Cultural experiences
    - Local food suggestions
    - General travel recommendations

    Do not invent exact prices, travel times,
    opening hours or reservation availability.

    Clearly mention information that requires
    verification before travelling.
    """

    try:
        return generate_text(prompt)
    except GeminiServiceError as exc:
        return f"Unable to generate itinerary: {exc}"


def build_live_itinerary(
    sites: list[Mapping[str, Any]], context: LiveContext
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return a live-adjusted stop list and its auditable rule-trigger log."""
    adjusted, triggers = apply_live_rules(sites, context)
    for index, stop in enumerate(adjusted):
        stop["day"] = index // 3 + 1
    return adjusted, triggers


def create_itinerary(
    city: str, days: int, interests: list[str]
) -> list[dict[str, Any]]:
    """Create a stable local-catalog itinerary without inventing site details."""
    from backend.heritage_data import load_heritage_sites

    destination = city.split(",")[0].strip().casefold()
    aliases = {"tanjore": "thanjavur", "mamallapuram": "mahabalipuram"}
    destination = aliases.get(destination, destination)
    candidates = [
        site
        for site in load_heritage_sites()
        if str(site.get("city", "")).casefold() == destination
    ]
    if not candidates:
        return []

    interest_terms = {
        term.casefold()
        for interest in interests
        for term in interest.split()
    }
    candidates.sort(
        key=lambda site: (
            -sum(
                1
                for tag in site.get("tags", [])
                if interest_terms.intersection(str(tag).casefold().split())
            ),
            site["name"].casefold(),
        )
    )
    selected = candidates[: max(1, days) * 3]
    return [
        {**site, "day": index // 3 + 1}
        for index, site in enumerate(selected)
    ]
