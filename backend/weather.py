
import requests


CITY_FALLBACKS = {
    "chennai": {"city": "Chennai", "country": "India", "latitude": 13.0827, "longitude": 80.2707},
    "coimbatore": {"city": "Coimbatore", "country": "India", "latitude": 11.0168, "longitude": 76.9558},
    "madurai": {"city": "Madurai", "country": "India", "latitude": 9.9252, "longitude": 78.1198},
    "thanjavur": {"city": "Thanjavur", "country": "India", "latitude": 10.7870, "longitude": 79.1378},
    "tanjore": {"city": "Thanjavur", "country": "India", "latitude": 10.7870, "longitude": 79.1378},
    "hampi": {"city": "Hampi", "country": "India", "latitude": 15.3350, "longitude": 76.4600},
    "agra": {"city": "Agra", "country": "India", "latitude": 27.1767, "longitude": 78.0081},
    "mahabalipuram": {"city": "Mahabalipuram", "country": "India", "latitude": 12.6190, "longitude": 80.1937},
    "mamallapuram": {"city": "Mahabalipuram", "country": "India", "latitude": 12.6190, "longitude": 80.1937},
    "delhi": {"city": "New Delhi", "country": "India", "latitude": 28.6139, "longitude": 77.2090},
    "jaipur": {"city": "Jaipur", "country": "India", "latitude": 26.9124, "longitude": 75.7873},
    "mysuru": {"city": "Mysuru", "country": "India", "latitude": 12.2958, "longitude": 76.6394},
    "mysore": {"city": "Mysuru", "country": "India", "latitude": 12.2958, "longitude": 76.6394},
}


def geocode_location(query):
    try:
        geo = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={
                "name": query,
                "count": 5,
                "language": "en",
                "format": "json",
                "countryCode": "IN"
            },
            headers={"User-Agent": "HeritageCompanion/2.1"},
            timeout=12
        )
        geo.raise_for_status()
        places = geo.json().get("results", [])

        place = next(
            (result for result in places if result.get("country_code") == "IN"),
            places[0] if places else None
        )
        if place is None:
            raise ValueError(f"Location '{query}' was not found.")

        return {
            "city": place["name"],
            "country": place.get("country", ""),
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "admin1": place.get("admin1", ""),
            "admin2": place.get("admin2", ""),
            "source": "live"
        }
    except (requests.RequestException, ValueError, KeyError):
        city_key = (query or "").split(",")[0].strip().lower()
        fallback = CITY_FALLBACKS.get(city_key)
        if fallback:
            return {**fallback, "admin1": "", "admin2": "", "source": "fallback"}
        raise ValueError(
            f"Could not locate '{query}'. Check the district and state spelling, then try again."
        )


def get_weather(city):
    place = geocode_location(city)
    if place["source"] == "fallback":
        return {
            **place,
            "temperature": None,
            "humidity": None,
            "feels_like": None,
            "wind": None,
            "precipitation": None,
            "weather_code": None,
            "updated": "Offline estimate",
            "source": "fallback"
        }

    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "wind_speed_10m,precipitation,weather_code"
                ),
                "timezone": "auto"
            },
            headers={"User-Agent": "HeritageCompanion/2.1"},
            timeout=12
        )
        response.raise_for_status()
        current = response.json()["current"]

        return {
            **place,
            "temperature": current["temperature_2m"],
            "humidity": current["relative_humidity_2m"],
            "feels_like": current["apparent_temperature"],
            "wind": current["wind_speed_10m"],
            "precipitation": current.get("precipitation"),
            "weather_code": current.get("weather_code"),
            "updated": current["time"],
            "source": "live"
        }
    except (requests.RequestException, KeyError, ValueError) as exc:
        fallback = CITY_FALLBACKS.get((city or "").split(",")[0].strip().lower())
        if fallback:
            return {
                **fallback,
                "temperature": None,
                "humidity": None,
                "feels_like": None,
                "wind": None,
                "precipitation": None,
                "weather_code": None,
                "updated": "Offline estimate",
                "source": "fallback",
                "error": "Live weather is unavailable; using offline location data."
            }
        return {
            **place,
            "temperature": None,
            "humidity": None,
            "feels_like": None,
            "wind": None,
            "precipitation": None,
            "weather_code": None,
            "updated": "Live weather unavailable",
            "source": "unavailable",
            "error": f"Live weather is unavailable for {place['city']}: {exc}"
        }
