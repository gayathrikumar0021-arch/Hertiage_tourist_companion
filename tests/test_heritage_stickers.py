import json
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree

import requests

from backend.stickers import (
    create_sticker_svg,
    get_nearby_heritage_sites,
    normalize_sticker_records,
    validate_live_location,
    validate_site_proximity,
)
from backend.vision import verify_visit_photo


class StickerLocationTests(unittest.TestCase):
    def setUp(self):
        self.location = {
            "latitude": 13.0336,
            "longitude": 80.2699,
            "accuracy": 40,
            "timestamp": 1_000_000,
        }
        self.site = {
            "id": "kapaleeshwarar-temple",
            "name": "Kapaleeshwarar Temple",
            "lat": 13.0336,
            "lon": 80.2699,
        }

    def test_accepts_fresh_accurate_location_at_site(self):
        valid, reason = validate_live_location(self.location, now_ms=1_010_000)
        self.assertTrue(valid, reason)
        near, reason = validate_site_proximity(self.site, self.location)
        self.assertTrue(near, reason)

    def test_rejects_stale_inaccurate_and_distant_location(self):
        stale, _ = validate_live_location(self.location, now_ms=1_400_000)
        inaccurate, _ = validate_live_location(
            {**self.location, "accuracy": 800},
            now_ms=1_010_000,
        )
        distant, _ = validate_site_proximity(
            self.site,
            {**self.location, "latitude": 13.05},
        )
        self.assertFalse(stale)
        self.assertFalse(inaccurate)
        self.assertFalse(distant)

    @patch("backend.stickers.requests.get", side_effect=requests.Timeout)
    def test_uses_nearby_curated_catalog_when_wikidata_is_down(self, request_get):
        sites, notice = get_nearby_heritage_sites(13.0336, 80.2699)
        self.assertEqual(request_get.call_count, 1)
        self.assertTrue(any(site["id"] == "kapaleeshwarar-temple" for site in sites))
        self.assertIn("Wikidata is unavailable", notice or "")

    @patch("backend.stickers.requests.get")
    def test_discovers_a_nearby_wikidata_site(self, request_get):
        response = Mock()
        response.json.return_value = {
            "results": {
                "bindings": [
                    {
                        "place": {"value": "https://www.wikidata.org/entity/Q123"},
                        "placeLabel": {"value": "Test Heritage Site"},
                        "location": {"value": "Point(80.2699 13.0336)"},
                    }
                ]
            }
        }
        request_get.return_value = response
        sites, notice = get_nearby_heritage_sites(13.0336, 80.2699)
        discovered = next(site for site in sites if site["id"] == "wikidata:Q123")
        self.assertIsNone(notice)
        self.assertEqual(discovered["source_url"], "https://www.wikidata.org/entity/Q123")
        query = request_get.call_args.kwargs["params"]["query"]
        self.assertIn("?place wdt:P17 wd:Q668", query)


class StickerStorageTests(unittest.TestCase):
    def test_normalizes_browser_records_and_drops_invalid_entries(self):
        records = normalize_sticker_records(
            [
                {
                    "id": "wikidata:Q123",
                    "name": "A Landmark",
                    "city": "Jaipur",
                    "lat": 26.9,
                    "lon": 75.8,
                    "verified_at": "2026-12-10T12:00:00+00:00",
                },
                {
                    "id": "wikidata:Q123",
                    "name": "Duplicate",
                    "lat": 26.9,
                    "lon": 75.8,
                    "verified_at": "2026-12-10",
                },
                {
                    "id": "not a site id",
                    "name": "Forged",
                    "lat": 26.9,
                    "lon": 75.8,
                    "verified_at": "2026-12-10",
                },
            ]
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source_url"], "https://www.wikidata.org/entity/Q123")

    def test_sticker_svg_escapes_site_content(self):
        svg = create_sticker_svg(
            {
                "name": "<script>alert(1)</script>",
                "city": "A & B",
                "verified_at": "2026-12-10T12:00:00+00:00",
            }
        )
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertIn("A &amp; B", svg)
        self.assertEqual(ElementTree.fromstring(svg).tag, "{http://www.w3.org/2000/svg}svg")


class VisitPhotoTests(unittest.TestCase):
    @patch("backend.vision.generate_text")
    def test_requires_person_landmark_site_match_and_confidence(self, generate):
        site = {"name": "Test Temple", "city": "Madurai", "type": "temple"}
        generate.return_value = json.dumps(
            {
                "person_visible": True,
                "landmark_visible": True,
                "site_match": True,
                "confidence": 0.92,
                "reason": "The person and candidate temple are clearly visible.",
            }
        )
        result = verify_visit_photo(b"image-bytes", "image/jpeg", site)
        self.assertTrue(result["verified"])
        config = generate.call_args.kwargs["config"]
        self.assertEqual(config.response_mime_type, "application/json")

    @patch("backend.vision.generate_text")
    def test_does_not_award_for_missing_person_or_low_confidence(self, generate):
        site = {"name": "Test Temple"}
        generate.return_value = json.dumps(
            {
                "person_visible": False,
                "landmark_visible": True,
                "site_match": True,
                "confidence": 0.99,
                "reason": "No person is visible.",
            }
        )
        result = verify_visit_photo(b"image-bytes", "image/jpeg", site)
        self.assertFalse(result["verified"])
        generate.return_value = json.dumps(
            {
                "person_visible": True,
                "landmark_visible": True,
                "site_match": True,
                "confidence": 0.70,
                "reason": "The image is unclear.",
            }
        )
        result = verify_visit_photo(b"image-bytes", "image/jpeg", site)
        self.assertFalse(result["verified"])


if __name__ == "__main__":
    unittest.main()
