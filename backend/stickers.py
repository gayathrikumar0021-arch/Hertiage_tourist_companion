import html
import logging
import math
import re
import time
from typing import Any

import requests

from backend.heritage_data import load_heritage_sites
from backend.rules_engine import haversine_km


logger = logging.getLogger(__name__)
WIKIDATA_ENDPOINT = "https://query.wikidata.org/sparql"
WIKIDATA_CLASSES = (
    "wd:Q44539 wd:Q33506 wd:Q839954 wd:Q4989906 wd:Q16560 wd:Q57821 "
    "wd:Q16970 wd:Q32815 wd:Q34627 wd:Q697295 wd:Q163687 wd:Q2319498 "
    "wd:Q173387 wd:Q207694"
)
INDIA_BOUNDS = (6.0, 37.5, 68.0, 98.0)
MAX_STICKER_RECORDS = 1000
STICKER_ID_PATTERN = re.compile(r"(?:wikidata:Q\d+|[a-z0-9][a-z0-9_-]{1,99})\Z")


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _inside_india(lat: float, lon: float) -> bool:
    south, north, west, east = INDIA_BOUNDS
    return south <= lat <= north and west <= lon <= east


def _catalog_sites_nearby(lat: float, lon: float, radius_km: float) -> list[dict[str, Any]]:
    nearby = []
    for site in load_heritage_sites():
        distance = haversine_km(lat, lon, float(site["lat"]), float(site["lon"]))
        if distance <= radius_km:
            nearby.append(
                {
                    "id": str(site["id"]),
                    "name": str(site["name"]),
                    "city": str(site.get("city", "")),
                    "lat": float(site["lat"]),
                    "lon": float(site["lon"]),
                    "type": ", ".join(str(tag) for tag in site.get("tags", [])[:3])
                    or "Heritage site",
                    "source": "Curated catalog",
                    "source_url": "",
                    "distance_km": round(distance, 2),
                }
            )
    return nearby


def get_nearby_heritage_sites(
    lat: float,
    lon: float,
    radius_km: float = 10.0,
) -> tuple[list[dict[str, Any]], str | None]:
    """Find nearby Indian heritage sites using Wikidata, with curated fallback."""
    latitude = _finite_number(lat)
    longitude = _finite_number(lon)
    radius = _finite_number(radius_km)
    if latitude is None or longitude is None:
        raise ValueError("A valid GPS location is required to find nearby heritage sites.")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("GPS coordinates are outside the valid latitude/longitude range.")
    if not _inside_india(latitude, longitude):
        return [], "Sticker discovery is currently available for locations in India."
    if radius is None or not 1 <= radius <= 25:
        raise ValueError("Heritage discovery radius must be between 1 and 25 km.")

    curated = _catalog_sites_nearby(latitude, longitude, radius)
    query = f"""
    SELECT DISTINCT ?place ?placeLabel ?location WHERE {{
      SERVICE wikibase:around {{
        ?place wdt:P625 ?location .
        bd:serviceParam wikibase:center "Point({longitude} {latitude})"^^geo:wktLiteral .
        bd:serviceParam wikibase:radius "{radius}" .
      }}
      ?place wdt:P17 wd:Q668 .
      ?place wdt:P31 ?class .
      VALUES ?class {{ {WIKIDATA_CLASSES} }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,hi,ta". }}
    }}
    LIMIT 100
    """
    try:
        response = requests.get(
            WIKIDATA_ENDPOINT,
            params={"query": query, "format": "json"},
            headers={
                "User-Agent": "HeritageCompanion/2.1 (heritage sticker discovery)",
                "Accept": "application/sparql-results+json",
            },
            timeout=15,
        )
        response.raise_for_status()
        bindings = response.json()["results"]["bindings"]
        if not isinstance(bindings, list):
            raise ValueError("Wikidata returned an invalid results list.")
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        logger.warning("Wikidata sticker discovery failed: %s", exc)
        if curated:
            return curated, "Wikidata is unavailable; showing nearby curated sites only."
        return [], "Nearby heritage discovery is unavailable right now. Please try again."

    sites_by_name = {site["name"].casefold(): site for site in curated}
    for item in bindings:
        item_url = item.get("place", {}).get("value", "")
        name = item.get("placeLabel", {}).get("value", "").strip()
        point = item.get("location", {}).get("value", "")
        if not item_url or not name:
            continue
        item_id = item_url.rstrip("/").rsplit("/", 1)[-1]
        if not re.fullmatch(r"Q\d+", item_id):
            continue
        try:
            point_values = point.removeprefix("Point(").removesuffix(")").split()
            item_lon, item_lat = (float(value) for value in point_values)
        except (ValueError, TypeError):
            continue
        if not _inside_india(item_lat, item_lon):
            continue
        distance = haversine_km(latitude, longitude, item_lat, item_lon)
        if distance > radius:
            continue
        if name.casefold() in sites_by_name:
            continue
        site = {
            "id": f"wikidata:{item_id}",
            "name": name,
            "city": "",
            "lat": item_lat,
            "lon": item_lon,
            "type": "Heritage site",
            "source": "Wikidata",
            "source_url": f"https://www.wikidata.org/entity/{item_id}",
            "distance_km": round(distance, 2),
        }
        sites_by_name[name.casefold()] = site

    sites = sorted(sites_by_name.values(), key=lambda item: item["distance_km"])
    return sites[:100], None


def validate_live_location(
    location: dict[str, Any] | None,
    now_ms: float | None = None,
) -> tuple[bool, str]:
    """Require a fresh, accurate browser geolocation fix for sticker claims."""
    if not isinstance(location, dict):
        return False, "Share your current browser location to continue."
    lat = _finite_number(location.get("latitude"))
    lon = _finite_number(location.get("longitude"))
    accuracy = _finite_number(location.get("accuracy"))
    timestamp = _finite_number(location.get("timestamp"))
    if lat is None or lon is None or accuracy is None or timestamp is None:
        return False, "A fresh GPS fix with accuracy details is required."
    if not -90 <= lat <= 90 or not -180 <= lon <= 180 or not _inside_india(lat, lon):
        return False, "Sticker location checks are available only for GPS fixes in India."
    if accuracy <= 0 or accuracy > 500:
        return False, "GPS accuracy is too low. Try again outdoors with location enabled."
    current_time = now_ms if now_ms is not None else time.time() * 1000
    age_ms = current_time - timestamp
    if age_ms < -30_000 or age_ms > 5 * 60 * 1000:
        return False, "That GPS fix is stale. Refresh your current location and try again."
    return True, "Fresh location received."


def validate_site_proximity(
    site: dict[str, Any],
    location: dict[str, Any],
) -> tuple[bool, str]:
    lat = _finite_number(location.get("latitude"))
    lon = _finite_number(location.get("longitude"))
    accuracy = _finite_number(location.get("accuracy"))
    site_lat = _finite_number(site.get("lat"))
    site_lon = _finite_number(site.get("lon"))
    if None in (lat, lon, accuracy, site_lat, site_lon):
        return False, "The place or GPS coordinates are incomplete."
    distance = haversine_km(lat, lon, site_lat, site_lon)
    allowed_distance = min(0.75, max(0.35, accuracy / 1000 * 2))
    if distance > allowed_distance:
        return (
            False,
            f"Your GPS fix is {distance:.2f} km from {site['name']}; "
            "move closer and refresh your location.",
        )
    return True, f"GPS is near {site['name']} ({distance:.2f} km)."


def normalize_sticker_records(value: Any) -> list[dict[str, Any]]:
    """Sanitize browser-stored sticker metadata before rendering it."""
    if not isinstance(value, list):
        return []
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in value[:MAX_STICKER_RECORDS]:
        if not isinstance(item, dict):
            continue
        site_id = str(item.get("id", ""))
        name = str(item.get("name", "")).strip()
        lat = _finite_number(item.get("lat"))
        lon = _finite_number(item.get("lon"))
        verified_at = str(item.get("verified_at", ""))[:40]
        if (
            not STICKER_ID_PATTERN.fullmatch(site_id)
            or not name
            or len(name) > 160
            or lat is None
            or lon is None
            or not -90 <= lat <= 90
            or not -180 <= lon <= 180
            or not verified_at
            or site_id in seen
        ):
            continue
        seen.add(site_id)
        source = "Wikidata" if site_id.startswith("wikidata:") else "Curated catalog"
        item_code = site_id.partition(":")[2]
        records.append(
            {
                "id": site_id,
                "name": name,
                "city": str(item.get("city", ""))[:100],
                "lat": lat,
                "lon": lon,
                "type": str(item.get("type", "Heritage site"))[:100],
                "source": source,
                "source_url": (
                    f"https://www.wikidata.org/entity/{item_code}"
                    if source == "Wikidata"
                    else ""
                ),
                "verified_at": verified_at,
            }
        )
    return records


def create_sticker_svg(record: dict[str, Any]) -> str:
    """Create a self-contained, downloadable heritage visit e-sticker."""
    name = html.escape(str(record.get("name", "Heritage site"))[:80])
    city = html.escape(str(record.get("city", "") or "India")[:60])
    visit_date = html.escape(str(record.get("verified_at", ""))[:10])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="stone" x1="0" x2="1" y1="0" y2="1">
      <stop offset="0" stop-color="#fffefa"/>
      <stop offset="1" stop-color="#edf3ee"/>
    </linearGradient>
  </defs>
  <circle cx="256" cy="256" r="238" fill="#245640"/>
  <circle cx="256" cy="256" r="220" fill="url(#stone)" stroke="#d2a15e" stroke-width="5"/>
  <path d="M176 246v-44c0-44 36-80 80-80s80 36 80 80v44h-24v-44c0-31-25-56-56-56s-56 25-56 56v44z" fill="#8e3f2d"/>
  <path d="M166 244h180v112H166z" fill="#245640"/>
  <path d="M194 356v-82h124v82M228 356v-54a28 28 0 0 1 56 0v54" fill="none" stroke="#fffefa" stroke-width="9"/>
  <text x="256" y="389" text-anchor="middle" fill="#173d2e" font-family="Georgia,serif" font-size="18" font-weight="700" letter-spacing="3">HERITAGE PASSPORT</text>
  <text x="256" y="422" text-anchor="middle" fill="#1c2c27" font-family="Arial,sans-serif" font-size="22" font-weight="700">{name}</text>
  <text x="256" y="449" text-anchor="middle" fill="#46564f" font-family="Arial,sans-serif" font-size="16">{city}</text>
  <text x="256" y="476" text-anchor="middle" fill="#704300" font-family="Arial,sans-serif" font-size="13" font-weight="700" letter-spacing="2">VISIT STAMP · {visit_date}</text>
</svg>"""
