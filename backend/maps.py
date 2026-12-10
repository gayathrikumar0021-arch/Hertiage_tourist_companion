
import logging

import requests
from backend.weather import geocode_location


logger = logging.getLogger(__name__)


CURATED_HERITAGE = {
    "coimbatore": [
        {"name": "Marudamalai Murugan Temple", "latitude": 11.0460, "longitude": 76.8667, "type": "temple", "description": "Hill temple dedicated to Lord Murugan."},
        {"name": "Dhyanalinga", "latitude": 10.9717, "longitude": 76.7426, "type": "spiritual", "description": "Meditative spiritual space in the Isha Yoga complex."},
        {"name": "Perur Pateeswarar Temple", "latitude": 10.9731, "longitude": 76.9146, "type": "temple", "description": "Ancient Shiva temple known for intricate stone work."},
        {"name": "Gass Forest Museum", "latitude": 11.0089, "longitude": 76.9310, "type": "museum", "description": "Historic museum displaying forestry specimens and models."},
    ],
    "chennai": [
        {"name": "Kapaleeshwarar Temple", "latitude": 13.0336, "longitude": 80.2699, "type": "temple", "description": "Iconic Dravidian temple in Mylapore."},
        {"name": "Fort St. George", "latitude": 13.0796, "longitude": 80.2878, "type": "historic", "description": "Historic British fort and home to the Government Museum."},
        {"name": "San Thome Basilica", "latitude": 13.0337, "longitude": 80.2791, "type": "church", "description": "Major basilica associated with Saint Thomas."},
        {"name": "Government Museum Chennai", "latitude": 13.0711, "longitude": 80.2565, "type": "museum", "description": "Large museum with archaeological and art collections."},
    ],
    "madurai": [
        {"name": "Meenakshi Amman Temple", "latitude": 9.9195, "longitude": 78.1193, "type": "temple", "description": "Historic temple complex renowned for sculpture and gopurams."},
        {"name": "Thirumalai Nayakkar Palace", "latitude": 9.9179, "longitude": 78.1248, "type": "palace", "description": "17th-century palace with Indo-Saracenic architecture."},
        {"name": "Gandhi Memorial Museum", "latitude": 9.9303, "longitude": 78.1357, "type": "museum", "description": "Museum documenting Gandhi's life and Indian history."},
    ],
    "thanjavur": [
        {"name": "Brihadeeswarar Temple", "latitude": 10.7828, "longitude": 79.1318, "type": "temple", "description": "UNESCO-listed Chola temple completed in 1010 CE."},
        {"name": "Thanjavur Palace", "latitude": 10.7831, "longitude": 79.1370, "type": "palace", "description": "Royal complex of the Maratha rulers of Thanjavur."},
        {"name": "Saraswathi Mahal Library", "latitude": 10.7832, "longitude": 79.1391, "type": "museum", "description": "Historic manuscript library in the palace complex."},
    ],
    "hampi": [
        {"name": "Virupaksha Temple", "latitude": 15.3350, "longitude": 76.4590, "type": "temple", "description": "Active temple at the heart of Hampi."},
        {"name": "Vijaya Vittala Temple", "latitude": 15.3431, "longitude": 76.4741, "type": "temple", "description": "UNESCO monument famous for its stone chariot."},
        {"name": "Hampi Bazaar", "latitude": 15.3365, "longitude": 76.4594, "type": "historic", "description": "Historic market street near Virupaksha Temple."},
    ],
    "agra": [
        {"name": "Taj Mahal", "latitude": 27.1751, "longitude": 78.0421, "type": "monument", "description": "UNESCO-listed Mughal mausoleum."},
        {"name": "Agra Fort", "latitude": 27.1795, "longitude": 78.0211, "type": "fort", "description": "Mughal fortress and UNESCO World Heritage Site."},
        {"name": "Itmad-ud-Daulah", "latitude": 27.1927, "longitude": 78.0310, "type": "monument", "description": "Marble Mughal mausoleum often called the Baby Taj."},
    ],
    "mahabalipuram": [
        {"name": "Shore Temple", "latitude": 12.6164, "longitude": 80.1989, "type": "temple", "description": "UNESCO-listed coastal Pallava temple complex."},
        {"name": "Pancha Rathas", "latitude": 12.6167, "longitude": 80.1922, "type": "monument", "description": "Five monolithic Pallava-era temple structures."},
        {"name": "Arjuna's Penance", "latitude": 12.6178, "longitude": 80.1939, "type": "historic", "description": "Large open-air rock relief from the Pallava period."},
        {"name": "Mahabalipuram Lighthouse", "latitude": 12.6148, "longitude": 80.1930, "type": "historic", "description": "Historic lighthouse overlooking the monument zone."},
    ],
    "mamallapuram": [
        {"name": "Shore Temple", "latitude": 12.6164, "longitude": 80.1989, "type": "temple", "description": "UNESCO-listed coastal Pallava temple complex."},
        {"name": "Pancha Rathas", "latitude": 12.6167, "longitude": 80.1922, "type": "monument", "description": "Five monolithic Pallava-era temple structures."},
        {"name": "Arjuna's Penance", "latitude": 12.6178, "longitude": 80.1939, "type": "historic", "description": "Large open-air rock relief from the Pallava period."},
        {"name": "Mahabalipuram Lighthouse", "latitude": 12.6148, "longitude": 80.1930, "type": "historic", "description": "Historic lighthouse overlooking the monument zone."},
    ],
}


def _fallback_places(city):
    key = (city or "").split(",")[0].strip().lower()
    normalized_key = key.replace(" ", "")
    if normalized_key in {"mahabalipuram", "mamallapuram"}:
        key = "mahabalipuram"
    if key in {"tanjore"}:
        key = "thanjavur"
    if key in {"mysore", "mysuru"}:
        key = "chennai"
        return []
    return CURATED_HERITAGE.get(key, [])


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    from math import asin, cos, radians, sin, sqrt
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    hav = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(hav))


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance used by mapped-place discovery."""
    return _distance_km(lat1, lon1, lat2, lon2)


def get_nearby_places(city, radius_km=20):
    """Find mapped heritage sites around any geocodable Indian district or city."""
    location = geocode_location(city)
    lat = location["latitude"]
    lon = location["longitude"]
    curated_places = [dict(place) for place in _fallback_places(city)]
    radius_km = max(1, min(int(radius_km), 50))

    query = f"""
    SELECT DISTINCT ?place ?placeLabel ?classLabel ?location ?description WHERE {{
      SERVICE wikibase:around {{
        ?place wdt:P625 ?location .
        bd:serviceParam wikibase:center "Point({lon} {lat})"^^geo:wktLiteral .
        bd:serviceParam wikibase:radius "{radius_km}" .
      }}
      ?place wdt:P31/wdt:P279* ?class .
      VALUES ?class {{
        wd:Q44539 wd:Q33506 wd:Q839954 wd:Q4989906 wd:Q16560 wd:Q57821
        wd:Q16970 wd:Q32815 wd:Q34627 wd:Q697295 wd:Q163687 wd:Q2319498
        wd:Q173387 wd:Q207694 wd:Q839954
      }}
      OPTIONAL {{
        ?place schema:description ?description .
        FILTER(LANG(?description) = "en")
      }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }}
    LIMIT 100
    """

    try:
        response = requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": query, "format": "json"},
            headers={
                "User-Agent": "HeritageCompanion/2.1 (heritage discovery)",
                "Accept": "application/sparql-results+json",
            },
            timeout=25
        )
        response.raise_for_status()
        bindings = response.json()["results"]["bindings"]
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        if not curated_places:
            raise RuntimeError(
                "Nearby heritage search is temporarily unavailable. Please try again."
            ) from exc
        logger.warning("Wikidata nearby search failed; using curated results: %s", exc)
        bindings = []

    places = []
    seen_names = set()
    seen_items = set()
    for item in bindings:
        item_uri = item.get("place", {}).get("value", "")
        name = item.get("placeLabel", {}).get("value", "").strip()
        coordinates = item.get("location", {}).get("value", "")
        if not item_uri or not name or item_uri in seen_items:
            continue

        try:
            longitude, latitude = map(
                float, coordinates.removeprefix("Point(").removesuffix(")").split()
            )
        except (ValueError, TypeError):
            continue

        seen_items.add(item_uri)
        place_type = item.get("classLabel", {}).get("value", "heritage site")
        description = item.get("description", {}).get("value")
        places.append({
            "name": name,
            "latitude": latitude,
            "longitude": longitude,
            "type": place_type,
            "description": description or f"Mapped {place_type.lower()} near {location['city']}.",
            "source": "Wikidata",
        })

    merged_places = []
    for place in places + curated_places:
        normalized_name = place["name"].strip().lower()
        if normalized_name not in seen_names:
            seen_names.add(normalized_name)
            place["distance_km"] = round(
                _distance_km(lat, lon, place["latitude"], place["longitude"]), 1
            )
            merged_places.append(place)

    return sorted(merged_places, key=lambda place: place["distance_km"])[:12]
