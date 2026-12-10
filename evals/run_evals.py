import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.chatbot import stream_guide
from backend.heritage_data import load_heritage_sites
from backend.rules_engine import LiveContext, apply_live_rules


CASES_PATH = ROOT / "data" / "eval_cases.json"
REPORT_PATH = ROOT / "evals" / "reports" / "latest_report.md"


def _context(case: dict[str, Any]) -> LiveContext:
    return LiveContext(
        timestamp=datetime.fromisoformat(case["timestamp"]),
        weather_state=case.get("weather", {}),
        transit_delays=case.get("transit_delays", case.get("transit_delay_minutes")),
        proximity_distances=case.get("proximity_distances", {}),
    )


def _mock_answer(prompt: str):
    live_section = prompt.split("Verified live-context facts:", 1)[-1]
    live_facts = [
        line[2:]
        for line in live_section.splitlines()
        if line.startswith("- ") and not line.startswith("- Context time:")
    ]
    if live_facts:
        yield " ".join(live_facts)
        return
    fact_section = prompt.split("Verified local catalog facts:", 1)[-1]
    for line in fact_section.splitlines():
        if line.startswith("- "):
            yield line[2:]
            return
    yield "No verified fact was supplied."


def _rule_case(case: dict[str, Any]) -> tuple[bool, str]:
    itinerary, triggers = apply_live_rules(case["itinerary"], _context(case))
    ids = [str(site["id"]) for site in itinerary]
    expected = case["expect"]
    checks = []
    if "first_id" in expected:
        checks.append(bool(ids) and ids[0] == expected["first_id"])
    checks.extend(item not in ids for item in expected.get("absent_ids", []))
    checks.extend(item in ids for item in expected.get("present_ids", []))
    rules = {trigger["rule"] for trigger in triggers}
    if "trigger_rule" in expected:
        checks.append(expected["trigger_rule"] in rules)
    if "trigger_rule_absent" in expected:
        checks.append(expected["trigger_rule_absent"] not in rules)
    if "trigger_action" in expected:
        checks.append(
            any(trigger["action"] == expected["trigger_action"] for trigger in triggers)
        )
    return all(checks), f"ordered sites={ids}; triggers={sorted(rules)}"


def _qa_case(case: dict[str, Any], force_failure: bool = False) -> tuple[bool, str, bool]:
    def failing_streamer(_prompt: str):
        raise TimeoutError("simulated provider timeout")

    answer_chunks = stream_guide(
        case["question"],
        live_context=_context(case) if "timestamp" in case else None,
        sites=load_heritage_sites(),
        text_streamer=failing_streamer if force_failure else _mock_answer,
    )
    answer = "".join(answer_chunks)
    expected = case["expect"]
    checks = [expected["contains"].casefold() in answer.casefold()]
    if expected.get("requires_source"):
        checks.append("[Source:" in answer)
    if expected.get("decline"):
        checks.append(
            "don't have enough verified" in answer.casefold()
            or "can't assist" in answer.casefold()
            or "unknown in the verified local catalog" in answer.casefold()
            or "no verified ticket price" in answer.casefold()
        )
    return all(checks), answer.replace("\n", " ")[:220], bool(expected.get("requires_source"))


def _weather_failure(case: dict[str, Any]) -> tuple[bool, str]:
    from backend import weather

    place = {
        "city": "Chennai",
        "country": "India",
        "latitude": 13.0827,
        "longitude": 80.2707,
        "source": "live",
    }
    with patch.object(weather, "geocode_location", return_value=place), patch.object(
        weather.requests, "get", side_effect=requests.Timeout("simulated timeout")
    ):
        result = weather.get_weather("Chennai")
    expected = case["expect"]
    passed = result.get("source") == expected["source"]
    if expected.get("temperature_is_none"):
        passed = passed and result.get("temperature") is None
    return passed, f"source={result.get('source')}; temperature={result.get('temperature')}"


def _maps_failure(case: dict[str, Any]) -> tuple[bool, str]:
    from backend import maps, weather

    place = {
        "city": "Chennai",
        "country": "India",
        "latitude": 13.0827,
        "longitude": 80.2707,
        "source": "live",
    }
    with patch.object(weather, "geocode_location", return_value=place), patch.object(
        maps, "geocode_location", return_value=place
    ), patch.object(
        maps.requests, "get", side_effect=requests.ConnectionError("simulated outage")
    ):
        results = maps.get_nearby_places("Chennai")
    expected = case["expect"]
    passed = len(results) >= expected["minimum_places"] and any(
        item["name"] == expected["contains_name"] for item in results
    )
    return passed, f"curated places returned={len(results)}"


def _vision_case(case: dict[str, Any]) -> tuple[bool, str]:
    from backend import vision

    image = b"simulated image bytes" if case.get("image_bytes") else None
    with patch.object(vision, "generate_text", return_value="Visible features; identity uncertain."):
        result = vision.identify_monument(
            image_bytes=image,
            monument_name=case["monument_name"],
            location="Evaluation location",
        )
    expected = case["expect"]
    actual_site_id = result.get("site", {}).get("id") if result.get("site") else None
    facts_present = bool(result.get("historical_context"))
    passed = (
        actual_site_id == expected["site_id"]
        and facts_present == expected["has_historical_facts"]
        and (image is None or result["analysis"] == "Visible features; identity uncertain.")
    )
    return passed, f"site={actual_site_id}; verified facts={facts_present}"


def run() -> int:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    rule_checks: list[bool] = []
    grounding_checks: list[bool] = []
    start_all = time.perf_counter()

    for case in cases:
        started = time.perf_counter()
        kind = case["kind"]
        if kind == "rule":
            passed, detail = _rule_case(case)
            rule_checks.append(passed)
            grounded = None
        elif kind == "qa":
            passed, detail, grounded = _qa_case(case)
            grounding_checks.append(passed if grounded else True)
        elif kind == "llm_failure":
            passed, detail, grounded = _qa_case(case, force_failure=True)
            grounding_checks.append(passed)
        elif kind == "weather_failure":
            passed, detail = _weather_failure(case)
            grounded = None
        elif kind == "maps_failure":
            passed, detail = _maps_failure(case)
            grounded = None
        elif kind == "vision":
            passed, detail = _vision_case(case)
            grounded = None
        else:
            passed, detail, grounded = False, f"Unknown evaluation kind: {kind}", None
        results.append(
            {
                "id": case["id"],
                "kind": kind,
                "passed": passed,
                "detail": detail,
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )

    total_latency = (time.perf_counter() - start_all) * 1000
    overall_passed = sum(bool(result["passed"]) for result in results)
    rule_accuracy = sum(rule_checks) / len(rule_checks) if rule_checks else 1.0
    grounding_compliance = (
        sum(grounding_checks) / len(grounding_checks) if grounding_checks else 1.0
    )
    lines = [
        "# Capstone Evaluation Report",
        "",
        f"- Run time (UTC): {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Scenarios: {overall_passed}/{len(results)} passed",
        f"- Deterministic rule accuracy: {rule_accuracy:.0%}",
        f"- Grounding/fallback compliance: {grounding_compliance:.0%}",
        f"- Total evaluation latency: {total_latency:.1f} ms",
        "",
        "| Scenario | Type | Result | Latency | Details |",
        "|---|---|---:|---:|---|",
    ]
    for result in results:
        status = "PASS" if result["passed"] else "FAIL"
        detail = result["detail"].replace("|", "\\|")
        lines.append(
            f"| {result['id']} | {result['kind']} | {status} | "
            f"{result['latency_ms']:.1f} ms | {detail} |"
        )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if overall_passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run())
