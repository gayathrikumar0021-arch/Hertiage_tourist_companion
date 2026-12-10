import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from backend.maps import distance_km


def build_live_context(
    lat: float | None = None,
    lon: float | None = None,
    weather_state: Mapping[str, Any] | None = None,
    transit_delay_minutes: float | None = None,
    timestamp: datetime | None = None,
    current_site: str | None = None,
) -> "LiveContext":
    from backend.heritage_data import load_heritage_sites
    from backend.travel import get_transit_status

    distances: dict[str, float] = {}
    if lat is not None and lon is not None:
        distances = {
            str(site["id"]): haversine_km(
                lat, lon, float(site["lat"]), float(site["lon"])
            )
            for site in load_heritage_sites()
        }
    return LiveContext(
        lat=lat,
        lon=lon,
        timestamp=timestamp or datetime.now().astimezone(),
        weather_state=weather_state or {},
        transit_delays=get_transit_status(transit_delay_minutes),
        proximity_distances=distances,
        current_site=current_site,
    )


@dataclass(frozen=True)
class LiveContext:
    lat: float | None = None
    lon: float | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now().astimezone())
    weather_state: Mapping[str, Any] = field(default_factory=dict)
    transit_delays: Mapping[str, Any] | float | None = None
    proximity_distances: Mapping[str, float] = field(default_factory=dict)
    current_site: str | None = None
    active_itinerary: tuple[str, ...] = ()
    rule_triggers: tuple[Mapping[str, Any], ...] = ()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return distance_km(lat1, lon1, lat2, lon2)


def _site_value(mapping: Mapping[str, Any], site: Mapping[str, Any]) -> Any:
    for key in (str(site.get("id", "")), str(site.get("name", ""))):
        if key in mapping:
            return mapping[key]
    return None


def _distance_km(site: Mapping[str, Any], context: LiveContext) -> float | None:
    supplied = _site_value(context.proximity_distances, site)
    if supplied is not None:
        return max(0.0, float(supplied))
    if context.lat is None or context.lon is None:
        return None
    return haversine_km(context.lat, context.lon, float(site["lat"]), float(site["lon"]))


def _transit_delay(site: Mapping[str, Any], context: LiveContext) -> float:
    delays = context.transit_delays
    if isinstance(delays, (int, float)):
        return max(0.0, float(delays))
    if isinstance(delays, Mapping):
        value = _site_value(delays, site)
        if value is None:
            value = delays.get("delay_minutes", delays.get("minutes", 0))
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _weather_flags(weather: Mapping[str, Any]) -> tuple[bool, bool]:
    description = " ".join(
        str(weather.get(key, "")) for key in ("condition", "description", "weather")
    ).casefold()
    weather_code = weather.get("weather_code")
    try:
        precipitation = float(weather.get("precipitation") or 0)
    except (TypeError, ValueError):
        precipitation = 0.0
    rain = (
        any(word in description for word in ("rain", "storm", "shower", "thunder"))
        or precipitation >= 1.0
        or weather_code in {51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99}
    )
    try:
        temperature = float(
            weather.get("feels_like")
            if weather.get("feels_like") is not None
            else weather.get("temperature")
        )
    except (TypeError, ValueError):
        temperature = 0.0
    heat = temperature >= 35 and 11 <= weather.get("_hour", 12) < 16
    return rain, heat


def _closing_minutes(opening_hours: Any) -> int | None:
    if not isinstance(opening_hours, str):
        return None
    matches = re.findall(r"(?<!\d)(\d{1,2}):(\d{2})", opening_hours)
    if len(matches) < 2:
        return None
    hour, minute = map(int, matches[-1])
    if hour > 23 or minute > 59:
        return None
    return hour * 60 + minute


def apply_live_rules(
    itinerary: list[Mapping[str, Any]], context: LiveContext
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply deterministic weather, heat, closing-time, and proximity rules."""
    weather = dict(context.weather_state)
    weather["_hour"] = context.timestamp.hour
    rain, peak_heat = _weather_flags(weather)
    triggers: list[dict[str, Any]] = []
    scored: list[tuple[float, int, dict[str, Any], list[str]]] = []
    original_ranks = {
        str(site.get("id", site.get("name", index))): index + 1
        for index, site in enumerate(itinerary)
    }

    if rain:
        triggers.append(
            {
                "rule": "severe_weather",
                "site_id": None,
                "action": "advisory",
                "reason": "Rain or storm conditions are present; sheltered stops are favored.",
            }
        )
    if peak_heat:
        triggers.append(
            {
                "rule": "peak_heat",
                "site_id": None,
                "action": "advisory",
                "reason": "Feels-like temperature is at least 35°C during 11:00–16:00; take a rest and hydrate.",
            }
        )

    for index, source_site in enumerate(itinerary):
        site = dict(source_site)
        site_id = str(site.get("id", site.get("name", index)))
        reasons: list[str] = []
        score = -index * 5.0
        distance = _distance_km(site, context)
        if distance is not None:
            site["live_distance_km"] = round(distance, 2)
            proximity_boost = max(0.0, 20.0 - distance * 2.0)
            score += proximity_boost
            if proximity_boost:
                reason = f"Nearby at {distance:.1f} km from the current location."
                reasons.append(reason)
                triggers.append(
                    {
                        "rule": "proximity",
                        "site_id": site_id,
                        "action": "prioritized",
                        "reason": reason,
                        "score_delta": round(proximity_boost, 1),
                    }
                )

        if rain:
            if site.get("is_indoor"):
                score += 25.0
                reason = "Sheltered/indoor venue prioritized during rain."
                reasons.append(reason)
                triggers.append(
                    {
                        "rule": "severe_weather",
                        "site_id": site_id,
                        "action": "prioritized",
                        "reason": reason,
                        "score_delta": 25.0,
                    }
                )
                if distance is not None and distance <= 10:
                    score += 10.0
            else:
                score -= 25.0
                reason = "Exposed outdoor venue deprioritized during rain."
                reasons.append(reason)
                triggers.append(
                    {
                        "rule": "severe_weather",
                        "site_id": site_id,
                        "action": "deprioritized",
                        "reason": reason,
                        "score_delta": -25.0,
                    }
                )

        if peak_heat:
            if site.get("is_indoor"):
                score += 20.0
                reason = "Indoor venue prioritized during peak midday heat."
                reasons.append(reason)
                triggers.append(
                    {
                        "rule": "peak_heat",
                        "site_id": site_id,
                        "action": "prioritized",
                        "reason": reason,
                        "score_delta": 20.0,
                    }
                )
            else:
                score -= 18.0
                reason = "Exposed outdoor venue deprioritized during peak midday heat."
                reasons.append(reason)
                triggers.append(
                    {
                        "rule": "peak_heat",
                        "site_id": site_id,
                        "action": "deprioritized",
                        "reason": reason,
                        "score_delta": -18.0,
                    }
                )

        closing = _closing_minutes(site.get("opening_hours"))
        if closing is not None:
            current_minute = context.timestamp.hour * 60 + context.timestamp.minute
            travel_minutes = (distance or 0.0) * 10.0 + _transit_delay(site, context)
            visit_minutes = max(0, int(site.get("visit_mins", 0)))
            if current_minute + travel_minutes + visit_minutes > closing:
                reason = (
                    "Removed because estimated travel, reported transit delay, and visit "
                    "duration do not fit before closing."
                )
                triggers.append(
                    {
                        "rule": "closing_time",
                        "site_id": site_id,
                        "action": "dropped",
                        "reason": reason,
                        "estimated_travel_minutes": round(travel_minutes, 1),
                    }
                )
                continue

        site["live_score"] = round(score, 1)
        site["adjustment_reasons"] = reasons
        scored.append((score, index, site, reasons))

    scored.sort(key=lambda item: (-item[0], item[1]))
    adjusted = [site for _, _, site, _ in scored]
    for new_rank, site in enumerate(adjusted, start=1):
        site_id = str(site.get("id", site.get("name", "")))
        old_rank = original_ranks.get(site_id)
        if old_rank is not None and old_rank != new_rank:
            reasons = site.get("adjustment_reasons") or ["Deterministic live score changed the stop order."]
            triggers.append(
                {
                    "rule": "reranking",
                    "site_id": site_id,
                    "action": "reordered",
                    "reason": reasons[0],
                    "before_rank": old_rank,
                    "after_rank": new_rank,
                }
            )
    return adjusted, triggers
