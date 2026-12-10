import html
import os
import sys
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))

from backend.chatbot import stream_guide
from backend.heritage_data import load_heritage_sites
from backend.itinerary import build_live_itinerary, create_itinerary
from backend.maps import get_nearby_places
from backend.rules_engine import LiveContext, build_live_context
from backend.stickers import (
    create_sticker_svg,
    get_nearby_heritage_sites,
    normalize_sticker_records,
    validate_live_location,
    validate_site_proximity,
)
from backend.vision import identify_monument, verify_visit_photo
from backend.voice import generate_audio
from backend.weather import get_weather


browser_location_component = components.declare_component(
    "heritage_browser_location",
    path=str(ROOT / "frontend" / "gps_component"),
)
auth_component = components.declare_component(
    "heritage_auth",
    path=str(ROOT / "frontend" / "auth_component"),
)
sticker_storage_component = components.declare_component(
    "heritage_sticker_storage",
    path=str(ROOT / "frontend" / "sticker_storage"),
)

NAV_ITEMS = [
    "Today", "Nearby", "Guide", "Scan", "Plan", "Stickers", "Weather", "Audio", "Account"
]
STATES_AND_UTS = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka",
    "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim",
    "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir",
    "Ladakh", "Lakshadweep", "Puducherry",
]

st.set_page_config(
    page_title="Heritage Companion",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
APP_URL = os.getenv("APP_URL", "http://localhost:8501").strip().rstrip("/")

css_path = ROOT / "frontend" / "styles.css"
if css_path.exists():
    st.markdown(
        f"<style>{css_path.read_text(encoding='utf-8')}</style>",
        unsafe_allow_html=True,
    )

for key, default in {
    "nav_page": "Today",
    "messages": [],
    "base_itinerary": [],
    "adjusted_itinerary": [],
    "rule_triggers": [],
    "heritage_result": None,
    "sticker_records": [],
    "sticker_store_loaded": False,
    "sticker_store_write_id": "",
    "sticker_location": None,
    "sticker_unlocked_notice": "",
    "city": "Chennai",
    "language": "English",
}.items():
    if key not in st.session_state:
        st.session_state[key] = default


@st.cache_data(ttl=60)
def cached_weather(city_name: str) -> dict[str, Any]:
    return get_weather(city_name)


@st.cache_data(ttl=900, show_spinner=False)
def cached_nearby_sticker_sites(
    latitude: float,
    longitude: float,
) -> tuple[list[dict[str, Any]], str | None]:
    return get_nearby_heritage_sites(latitude, longitude)


def _safe(value: Any) -> str:
    return html.escape(str(value))


def _site_name(site_id: Any, sites_by_id: dict[str, dict[str, Any]]) -> str:
    return str(sites_by_id.get(str(site_id), {}).get("name", site_id or "Nearby site"))


def _set_question(question: str) -> None:
    st.session_state.pending_chat_question = question
    st.session_state.nav_page = "Guide"


def _set_page(page: str) -> None:
    st.session_state.nav_page = page


def _render_header(title: str, subtitle: str, eyebrow: str = "FIELD NOTES · INDIA") -> None:
    st.markdown(
        f"""
        <div class="page-intro">
            <div class="eyebrow">{_safe(eyebrow)}</div>
            <h1>{_safe(title)}</h1>
            <p>{_safe(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _weather_timestamp(weather: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(weather.get("updated", "")))
    except ValueError:
        return None


def _adjustment_copy(
    trigger: dict[str, Any],
    sites_by_id: dict[str, dict[str, Any]],
) -> str | None:
    rule = trigger.get("rule")
    action = trigger.get("action")
    site = _site_name(trigger.get("site_id"), sites_by_id)
    if rule == "severe_weather" and action == "advisory":
        return "Rain nearby · sheltered stops moved up"
    if rule == "severe_weather" and action == "prioritized":
        return f"Rain plan · {site} moved up"
    if rule == "peak_heat" and action == "advisory":
        return "Peak heat · pause, hydrate, and favor shade"
    if rule == "peak_heat" and action == "prioritized":
        return f"Cooler stop · {site} moved up"
    if rule == "closing_time" and action == "dropped":
        return f"Closing soon · {site} removed from this visit"
    if rule == "proximity" and action == "prioritized":
        distance = trigger.get("reason", "")
        return f"Close by · {site} — {distance.split(' at ')[-1]}"
    if rule == "reranking" and action == "reordered":
        return f"Route adjusted · {site} is now stop {trigger.get('after_rank')}"
    return None


@st.fragment(run_every="60s")
def live_context_panel(
    city: str,
    latitude: float | None,
    longitude: float | None,
    delay_minutes: float | None,
    current_site: str | None,
) -> None:
    sites = load_heritage_sites()
    sites_by_id = {str(site["id"]): site for site in sites}
    try:
        weather = cached_weather(city)
        st.session_state.live_weather = weather
    except Exception as exc:
        weather = st.session_state.get("live_weather", {})
        st.warning(f"Couldn’t refresh local conditions. Showing the last available reading. ({exc})")

    context_lat = latitude if latitude is not None else weather.get("latitude")
    context_lon = longitude if longitude is not None else weather.get("longitude")
    context = build_live_context(
        lat=context_lat,
        lon=context_lon,
        weather_state=weather,
        transit_delay_minutes=delay_minutes,
        timestamp=_weather_timestamp(weather),
        current_site=current_site,
    )
    adjusted, triggers = build_live_itinerary(
        st.session_state.get("base_itinerary", []), context
    )
    context = replace(
        context,
        active_itinerary=tuple(site["name"] for site in adjusted),
        rule_triggers=tuple(triggers),
    )
    st.session_state.live_context = context
    st.session_state.adjusted_itinerary = adjusted
    st.session_state.rule_triggers = triggers

    temperature = weather.get("feels_like", weather.get("temperature"))
    weather_text = (
        f"{temperature}°C feels like"
        if temperature is not None
        else "Weather unavailable"
    )
    weather_source = weather.get("source", "unavailable")
    weather_class = "is-live" if weather_source == "live" else "is-warm"
    transit_text = (
        f"{delay_minutes:g} min reported delay"
        if delay_minutes is not None
        else "Transit feed unavailable"
    )
    nearby_sites = []
    if context_lat is not None and context_lon is not None:
        nearby_sites = sorted(
            (
                (
                    site,
                    context.proximity_distances.get(str(site["id"])),
                )
                for site in sites
            ),
            key=lambda item: item[1] if item[1] is not None else float("inf"),
        )[:1]
    nearest = nearby_sites[0] if nearby_sites else None
    nearest_label = (
        f"{nearest[0]['name']} · {nearest[1]:.1f} km"
        if nearest and nearest[1] is not None
        else "Add coordinates for nearby sites"
    )

    pills = [
        f'<span class="status-pill {weather_class}"><span class="status-dot"></span>{_safe(weather_text)}</span>',
        f'<span class="status-pill">{_safe(transit_text)}</span>',
        f'<span class="status-pill">{_safe(nearest_label)}</span>',
    ]
    for trigger in triggers:
        if trigger.get("action") not in {"advisory", "dropped", "reordered"}:
            continue
        copy = _adjustment_copy(trigger, sites_by_id)
        if not copy:
            continue
        if trigger.get("rule") == "severe_weather":
            pill_class = "is-alert"
        elif trigger.get("rule") == "peak_heat":
            pill_class = "is-warm"
        else:
            pill_class = "is-live"
        pill = f'<span class="status-pill {pill_class}">{_safe(copy)}</span>'
        if pill not in pills:
            pills.append(pill)
    st.markdown(
        f'<div class="live-strip" aria-label="Live travel context">{"".join(pills)}</div>',
        unsafe_allow_html=True,
    )
    if weather.get("error"):
        st.caption(str(weather["error"]))

    with st.expander("More live details"):
        st.caption(f"Weather source: {weather_source} · Updated: {weather.get('updated', 'not available')}")
        st.caption(
            "Location: "
            + (
                f"{context_lat:.4f}, {context_lon:.4f}"
                if context_lat is not None and context_lon is not None
                else "not set — enter coordinates in Location settings"
            )
        )
        if weather.get("humidity") is not None:
            st.caption(f"Humidity {weather['humidity']}% · Wind {weather.get('wind', '—')} km/h")
        if triggers:
            st.json(triggers, expanded=False)


@st.fragment(run_every="60s")
def live_route_panel() -> None:
    route = st.session_state.get("adjusted_itinerary", [])
    triggers = st.session_state.get("rule_triggers", [])
    sites_by_id = {str(site["id"]): site for site in load_heritage_sites()}
    if not st.session_state.get("base_itinerary"):
        st.markdown(
            '<div class="empty-state"><strong>No route yet.</strong>Build a local-catalog itinerary and this plan will adapt as conditions change.</div>',
            unsafe_allow_html=True,
        )
        return
    with st.container(border=True):
        st.markdown("#### Today’s route")
        for index, stop in enumerate(route, start=1):
            distance = stop.get("live_distance_km")
            distance_badge = (
                f'<span class="distance-pill">{distance:.1f} km</span>'
                if distance is not None
                else ""
            )
            detail = (
                f"{stop.get('visit_mins', '—')} min suggested visit"
                f" · {_safe(stop.get('opening_hours', 'Hours unverified'))}"
            )
            st.markdown(
                f"""
                <div class="stop-card">
                    <div class="stop-index">{index:02d}</div>
                    <div>
                        <div class="stop-title">{_safe(stop['name'])}</div>
                        <div class="stop-detail">{detail}</div>
                    </div>
                    {distance_badge}
                </div>
                """,
                unsafe_allow_html=True,
            )
        changes = [
            _adjustment_copy(trigger, sites_by_id)
            for trigger in triggers
            if trigger.get("action") in {"reordered", "dropped"}
        ]
        changes = list(dict.fromkeys(message for message in changes if message))
        if changes:
            st.markdown(
                f"""
                <div class="adjustment-card">
                    <strong>Plan, made transparent</strong>
                    {''.join(f'<div class="adjustment-line"><span>↳</span><span>{_safe(message)}</span></div>' for message in changes)}
                </div>
                """,
                unsafe_allow_html=True,
            )
        elif triggers:
            st.caption("Live conditions are being considered; the stop order is unchanged.")


def _render_nearest(context: LiveContext | None, current_site: str | None) -> dict[str, Any] | None:
    sites = load_heritage_sites()
    if current_site:
        selected = next((site for site in sites if site["name"] == current_site), None)
        if selected:
            return selected
    if context and context.proximity_distances:
        nearest_id = min(context.proximity_distances, key=context.proximity_distances.get)
        return next((site for site in sites if site["id"] == nearest_id), None)
    return None


def _render_today(current_site: str | None) -> None:
    _render_header(
        "A little closer to the story.",
        "Your day, shaped by place, weather, and the time you have.",
        "YOUR HERITAGE COMPANION",
    )
    context = st.session_state.get("live_context")
    nearest = _render_nearest(context, current_site)
    if nearest:
        distance = (
            context.proximity_distances.get(nearest["id"])
            if context
            else None
        )
        distance_text = f"{distance:.1f} km from your location" if distance is not None else nearest["city"]
        fact = nearest.get("historical_facts", [{}])[0].get("claim", "")
        st.markdown(
            f"""
            <div class="landmark-card">
                <div class="eyebrow">NEAREST IN YOUR GUIDE</div>
                <h2>{_safe(nearest['name'])}</h2>
                <p>{_safe(fact)}</p>
                <div class="landmark-meta">
                    <span class="tag-pill">{_safe(distance_text)}</span>
                    <span class="tag-pill">{'Sheltered' if nearest['is_indoor'] else 'Mostly outdoors'}</span>
                    <span class="tag-pill">{nearest.get('visit_mins', '—')} min suggested</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        left, right = st.columns(2)
        with left:
            st.button(
                "Ask about this place",
                key="home_ask_nearest",
                use_container_width=True,
                on_click=_set_question,
                args=(f"What should I notice at {nearest['name']}?",),
            )
        with right:
            st.button(
                "Inspect a detail",
                key="home_scan_nearest",
                use_container_width=True,
                on_click=_set_page,
                args=("Scan",),
            )
    else:
        st.markdown(
            """
            <div class="empty-state">
                <strong>Your location can stay private.</strong>
                Choose a current site or add coordinates in Location settings to see the nearest catalog landmark.
                If location is unavailable, the guide still works by destination.
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown('<div class="section-title">Your route</div>', unsafe_allow_html=True)
    live_route_panel()

    st.markdown('<div class="section-title">A useful question to start</div>', unsafe_allow_html=True)
    site_name = nearest["name"] if nearest else "a heritage site"
    quick_questions = [
        f"What should I notice at {site_name}?",
        f"Tell me the verified history of {site_name}.",
    ]
    quick_cols = st.columns(2)
    for index, question in enumerate(quick_questions):
        with quick_cols[index]:
            st.button(
                question,
                key=f"today_quick_{index}",
                use_container_width=True,
                on_click=_set_question,
                args=(question,),
            )

    if not st.session_state.get("base_itinerary"):
        st.button(
            "Plan a gentle day",
            key="today_plan",
            on_click=_set_page,
            args=("Plan",),
        )


def _render_nearby(city: str) -> None:
    _render_header("Find your next stop.", "A small radius, a good walk, and stories worth noticing.", "EXPLORE NEARBY")
    city_col, state_col = st.columns([1.2, 1])
    with city_col:
        nearby_city = st.text_input("Town or city", value=city, key="nearby_city")
    with state_col:
        state = st.selectbox("State / union territory", STATES_AND_UTS, index=STATES_AND_UTS.index("Tamil Nadu"), key="nearby_state")
    radius_col, action_col = st.columns([1, 2], vertical_alignment="bottom")
    with radius_col:
        radius = st.slider("Search radius", 5, 50, 20, step=5, format="%d km", key="nearby_radius")
    with action_col:
        search = st.button("Show nearby heritage", use_container_width=True)
    if search:
        if not nearby_city.strip():
            st.warning("Add a town or city to look around.")
        else:
            with st.spinner("Looking for nearby places…"):
                try:
                    places = get_nearby_places(f"{nearby_city}, {state}, India", radius_km=radius)
                    st.session_state.nearby_places = places
                    st.session_state.nearby_label = f"{nearby_city}, {state}"
                except Exception as exc:
                    st.session_state.nearby_places = []
                    st.error(f"Nearby search is unavailable right now. Try again shortly. ({exc})")
    places = st.session_state.get("nearby_places", [])
    if places:
        categories = ["All"] + sorted({str(place.get("type", "heritage")).title() for place in places})
        category = st.selectbox("Filter places", categories)
        filtered = [
            place for place in places
            if category == "All" or str(place.get("type", "heritage")).title() == category
        ]
        result_col, map_col = st.columns([1, 1.15])
        with result_col:
            st.caption(f"{len(filtered)} places · {st.session_state.get('nearby_label', nearby_city)}")
            for place in filtered:
                name = _safe(place.get("name", "Heritage place"))
                description = _safe(place.get("description") or "A place to explore at your own pace.")
                distance = place.get("distance_km")
                distance_text = f"{distance:.1f} km away" if isinstance(distance, (int, float)) else "Nearby"
                st.markdown(
                    f"""
                    <div class="place-card">
                        <div class="place-card-type">{_safe(str(place.get('type', 'heritage')).replace('_', ' '))}</div>
                        <h3>{name}</h3>
                        <p>{description}</p>
                        <div class="place-card-distance">{distance_text}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        with map_col:
            frame = pd.DataFrame(filtered)
            if not frame.empty and {"latitude", "longitude"}.issubset(frame.columns):
                st.map(frame, latitude="latitude", longitude="longitude", use_container_width=True)
    elif search:
        st.markdown(
            '<div class="empty-state"><strong>No mapped places found in this radius.</strong>Try a wider search or check the town spelling.</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="empty-state"><strong>Choose a place to begin.</strong>Results use mapped listings; availability and opening details should be confirmed locally.</div>',
            unsafe_allow_html=True,
        )


def _render_guide(language: str) -> None:
    _render_header("Ask the local guide.", "Grounded in the heritage catalog, with live context when available.", "CONVERSATION")
    sites = load_heritage_sites()
    context = st.session_state.get("live_context")
    nearest = _render_nearest(context, st.session_state.get("current_site"))
    if not st.session_state.messages:
        site_name = nearest["name"] if nearest else "heritage sites"
        st.markdown(
            f"""
            <div class="chat-welcome">
                <div class="eyebrow">A THOUGHTFUL FIRST QUESTION</div>
                <h2>What would you like to notice?</h2>
                <p>Ask about { _safe(site_name) }, architecture, local context, or your route.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        questions = [
            f"What should I notice at {site_name}?",
            f"What verified history is known about {site_name}?",
            "How has the live weather changed my route?",
        ]
        cols = st.columns(len(questions))
        for index, question in enumerate(questions):
            with cols[index]:
                st.button(
                    question,
                    key=f"guide_suggestion_{index}",
                    use_container_width=True,
                    on_click=_set_question,
                    args=(question,),
                )

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    question = st.chat_input("Ask about a place, a detail, or today’s route…")
    if not question and st.session_state.get("pending_chat_question"):
        question = st.session_state.pop("pending_chat_question")
    if question:
        history = list(st.session_state.messages)
        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            try:
                answer = st.write_stream(
                    stream_guide(
                        question,
                        language=language,
                        history=history[-8:],
                        live_context=context,
                        sites=sites,
                    )
                )
            except Exception as exc:
                answer = "I couldn’t reach the guide just now. Your saved conversation is still here; try again in a moment."
                st.warning(f"{answer} ({exc})")
        st.session_state.messages.append({"role": "assistant", "content": answer or ""})


def _render_scan(city: str, language: str, latitude: float | None, longitude: float | None) -> None:
    _render_header("Look closer.", "Photograph a carving or inscription, or choose a known landmark for grounded context.", "CAMERA & DETAIL")
    city_sites = [
        site["name"] for site in load_heritage_sites()
        if site.get("city", "").casefold() == city.split(",")[0].strip().casefold()
    ]
    mode = st.radio("Choose how to begin", ["Camera", "Upload", "Site name"], horizontal=True)
    image = None
    name = ""
    if mode == "Camera":
        image = st.camera_input("Frame a carving or inscription", help="Hold steady and fill the frame with the detail.")
    elif mode == "Upload":
        image = st.file_uploader("Choose a clear image", type=["jpg", "jpeg", "png"])
    else:
        options = ["Choose a catalog site"] + city_sites + [site["name"] for site in load_heritage_sites() if site["name"] not in city_sites]
        selected_name = st.selectbox("Heritage site", options)
        name = "" if selected_name == "Choose a catalog site" else selected_name

    site_options = ["Not selected"] + city_sites
    current_site = st.selectbox("Current site (optional)", site_options, key="scan_current_site")
    if st.button("Read this detail", use_container_width=True):
        if not image and not name:
            st.info("Add a photo or choose a site name to continue.")
        else:
            with st.spinner("Looking for visible details and verified local context…"):
                try:
                    st.session_state.heritage_result = identify_monument(
                        image_bytes=image.getvalue() if image else None,
                        mime_type=image.type if image else "image/jpeg",
                        language=language,
                        location=city,
                        monument_name=name,
                        current_site=current_site if current_site != "Not selected" else "",
                        lat=latitude,
                        lon=longitude,
                        live_context={
                            "weather": st.session_state.get("live_weather", {}),
                            "rule_triggers": st.session_state.get("rule_triggers", []),
                        },
                    )
                except Exception as exc:
                    st.error(f"Couldn’t inspect this image. Try a smaller, clearer photo. ({exc})")
    if image:
        st.image(image, caption="Your image stays in this session.", use_container_width=True)
    result = st.session_state.get("heritage_result")
    if result:
        if result.get("site"):
            st.markdown(f"### {result['site']['name']} · {result['site']['city']}")
        st.markdown(result.get("analysis", "No visual analysis available."))
        facts = result.get("historical_context", [])
        if facts:
            with st.expander("Verified catalog context", expanded=True):
                for fact in facts:
                    st.markdown(f"- {fact['claim']}  \n  _Source: {fact['source']}_")
        if result.get("architectural_highlights"):
            st.markdown(
                '<div class="site-facts">'
                + "".join(f"<span>{_safe(tag)}</span>" for tag in result["architectural_highlights"])
                + "</div>",
                unsafe_allow_html=True,
            )
        st.caption(result.get("identification_uncertainty", "Visual identification can be uncertain."))


def _render_stickers() -> None:
    _render_header(
        "Keep a little piece of the visit.",
        "Build a personal heritage passport with one AI-assisted e-sticker for each place you explore.",
        "HERITAGE PASSPORT",
    )
    stored = sticker_storage_component(
        records=st.session_state.sticker_records,
        write_request_id=st.session_state.sticker_store_write_id,
        key="heritage_sticker_store",
        default=None,
        height=1,
    )
    if isinstance(stored, dict):
        if stored.get("status") == "error":
            st.warning(
                "Browser storage is unavailable. New stickers will stay in this app session only. "
                + str(stored.get("message", ""))
            )
        elif (
            stored.get("status") == "loaded"
            and not st.session_state.sticker_store_loaded
        ):
            st.session_state.sticker_records = normalize_sticker_records(
                stored.get("records")
            )
            st.session_state.sticker_store_loaded = True
    notice = st.session_state.pop("sticker_unlocked_notice", "")
    if notice:
        st.success(notice)

    st.markdown(
        """
        <div class="sticker-policy">
            <strong>How a stamp is checked</strong>
            <span>Fresh browser GPS must be near the chosen place, and the uploaded photo must show a person and that landmark. The AI does not identify faces or prove who the person is. Your photo is sent to Gemini only after consent; it is not saved with your collection.</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    location_fix = browser_location_component(
        key="sticker_browser_location",
        default=None,
    )
    if isinstance(location_fix, dict):
        st.session_state.sticker_location = location_fix
    location = st.session_state.get("sticker_location")

    records = st.session_state.sticker_records
    if records:
        st.markdown(f'<div class="section-title">Your collection · {len(records)}</div>', unsafe_allow_html=True)
        sticker_columns = st.columns(3)
        for index, record in enumerate(records):
            with sticker_columns[index % len(sticker_columns)]:
                st.markdown(
                    f"""
                    <div class="sticker-card">
                        <div class="sticker-seal">✦</div>
                        <div class="sticker-kicker">HERITAGE PASSPORT</div>
                        <div class="sticker-title">{_safe(record["name"])}</div>
                        <div class="sticker-place">{_safe(record.get("city") or "India")}</div>
                        <div class="sticker-date">VISIT STAMP · {_safe(record["verified_at"][:10])}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.download_button(
                    "Download e-sticker",
                    data=create_sticker_svg(record),
                    file_name=f"heritage-sticker-{index + 1}.svg",
                    mime="image/svg+xml",
                    key=f"heritage_sticker_download_{index}",
                    use_container_width=True,
                )
    else:
        st.markdown(
            '<div class="empty-state"><strong>Your passport is waiting.</strong>Share your location and verify your first visit to unlock a downloadable e-sticker.</div>',
            unsafe_allow_html=True,
        )

    valid_location, location_message = validate_live_location(location)
    if not valid_location:
        st.info(location_message)
        return
    st.success(
        f"Current location ready · ±{float(location['accuracy']):.0f} m accuracy. "
        "Coordinates are used only to find nearby places and check this visit."
    )

    with st.spinner("Finding mapped heritage places near you…"):
        sites, discovery_note = cached_nearby_sticker_sites(
            float(location["latitude"]),
            float(location["longitude"]),
        )
    if discovery_note:
        st.warning(discovery_note)
    st.caption(
        "Nearby entries combine the curated catalog with Wikidata. Coverage may be incomplete; "
        "mapped labels are not an official site directory."
    )
    if not sites:
        st.info("No mapped heritage places were found nearby. Try again at a listed heritage site.")
        return

    site = st.selectbox(
        "Choose the heritage place shown in your photo",
        sites,
        format_func=lambda item: (
            f"{item['name']} · {item['distance_km']:.1f} km"
        ),
        key="sticker_selected_site",
    )
    near_site, proximity_message = validate_site_proximity(site, location)
    st.caption(proximity_message)
    photo = st.file_uploader(
        "Upload a photo showing you with this place",
        type=["jpg", "jpeg", "png"],
        key="sticker_visit_photo",
        help="JPEG or PNG, up to 10 MB. The uploaded file is used for this check only.",
    )
    user_in_photo = st.checkbox(
        "I am clearly visible in this photo.",
        key="sticker_user_attestation",
    )
    photo_consent = st.checkbox(
        "I consent to send this photo to Gemini for visual verification.",
        key="sticker_photo_consent",
    )
    if st.button(
        "Verify visit and unlock sticker",
        use_container_width=True,
        disabled=not near_site,
    ):
        existing_ids = {record["id"] for record in st.session_state.sticker_records}
        if site["id"] in existing_ids:
            st.info("You already have this place’s e-sticker.")
        elif photo is None:
            st.info("Upload a photo showing you and the landmark first.")
        elif not user_in_photo:
            st.info("Confirm that you are visible in the uploaded photo.")
        elif not photo_consent:
            st.info("Give consent before the image is sent for visual verification.")
        else:
            try:
                with st.spinner("Checking the photo for a person and this landmark…"):
                    assessment = verify_visit_photo(
                        image_bytes=photo.getvalue(),
                        mime_type=photo.type or "image/jpeg",
                        site=site,
                    )
                if not assessment["verified"]:
                    st.warning(
                        "No sticker was unlocked. "
                        + assessment["reason"]
                        + f" Visual confidence: {assessment['confidence']:.0%}."
                    )
                else:
                    record = {
                        "id": site["id"],
                        "name": site["name"],
                        "city": site.get("city", ""),
                        "lat": site["lat"],
                        "lon": site["lon"],
                        "type": site.get("type", "Heritage site"),
                        "verified_at": datetime.now(timezone.utc).isoformat(
                            timespec="seconds"
                        ),
                    }
                    st.session_state.sticker_records = normalize_sticker_records(
                        [*st.session_state.sticker_records, record]
                    )
                    st.session_state.sticker_store_write_id = uuid.uuid4().hex
                    st.session_state.sticker_unlocked_notice = (
                        f"{site['name']} e-sticker unlocked. It is saved in this browser."
                    )
                    st.rerun()
            except Exception as exc:
                st.error(f"Photo verification failed; no sticker was awarded. ({exc})")


def _render_plan(city: str, latitude: float | None, longitude: float | None, delay_minutes: float | None) -> None:
    _render_header("Make room for the day.", "A clear, local-catalog route that adapts to weather, time, and distance.", "ITINERARY")
    with st.container(border=True):
        destination = st.text_input("Destination", value=city, key="plan_city")
        days = st.slider("Days", min_value=1, max_value=7, value=1)
        interests = st.multiselect(
            "What draws you in?",
            ["Temples", "Architecture", "Museums", "History", "Culture", "Photography"],
            default=["History", "Architecture"],
        )
        if st.button("Build my route", use_container_width=True):
            route = create_itinerary(destination, days, interests)
            st.session_state.base_itinerary = route
            if not route:
                st.info("No curated stops for that destination yet. Try Chennai, Madurai, Thanjavur, Hampi, Agra, or another catalog city.")
            else:
                context = build_live_context(
                    lat=latitude,
                    lon=longitude,
                    weather_state=st.session_state.get("live_weather", {}),
                    transit_delay_minutes=delay_minutes,
                    current_site=(
                        None
                        if st.session_state.get("current_site") == "Not selected"
                        else st.session_state.get("current_site")
                    ),
                )
                adjusted, triggers = build_live_itinerary(route, context)
                st.session_state.adjusted_itinerary = adjusted
                st.session_state.rule_triggers = triggers
                st.success(f"Your {len(adjusted)}-stop route is ready. Live context will refresh on its own.")
    route = st.session_state.get("adjusted_itinerary", [])
    st.markdown('<div class="section-title">Your live route</div>', unsafe_allow_html=True)
    live_route_panel()
    if route:
        with st.expander("Download a plain-text copy"):
            text = "\n".join(
                f"Day {stop.get('day', 1)} · {stop['name']} — {stop.get('visit_mins', '—')} min"
                for stop in route
            )
            st.download_button("Download route", text, file_name="heritage-route.txt", use_container_width=True)
def _render_weather() -> None:
    _render_header("Weather for the walk.", "Live readings help you pace the day; they are not a safety forecast.", "FIELD CONDITIONS")
    weather = st.session_state.get("live_weather", {})
    if not weather:
        st.markdown(
            '<div class="empty-state"><strong>Conditions not available yet.</strong>We’ll keep the last known reading if the weather service is offline.</div>',
            unsafe_allow_html=True,
        )
        return
    if weather.get("source") != "live":
        st.info("Live weather is unavailable. Use local guidance and check conditions before setting out.")
    columns = st.columns(4)
    for column, label, value, unit in [
        (columns[0], "Temperature", weather.get("temperature"), "°C"),
        (columns[1], "Feels like", weather.get("feels_like"), "°C"),
        (columns[2], "Humidity", weather.get("humidity"), "%"),
        (columns[3], "Wind", weather.get("wind"), " km/h"),
    ]:
        column.metric(label, f"{value}{unit}" if value is not None else "—")
    with st.expander("Weather reading details"):
        st.caption(f"Source: {weather.get('source', 'unknown')} · Updated: {weather.get('updated', 'not available')}")
        if weather.get("error"):
            st.caption(weather["error"])


def _audio_text(value: Any) -> str:
    if isinstance(value, dict):
        facts = value.get("historical_context", [])
        return "\n".join(str(fact.get("claim", "")) for fact in facts) or str(value.get("analysis", ""))
    return str(value or "")


def _render_audio(language: str) -> None:
    _render_header("Listen at your own pace.", "Turn a verified story or your own notes into a short audio guide.", "AUDIO GUIDE")
    text = st.text_area(
        "Narration text",
        value=_audio_text(st.session_state.get("heritage_result")),
        height=170,
        placeholder="Paste or write a short heritage story…",
    )
    if st.button("Make audio guide", use_container_width=True):
        if not text.strip():
            st.info("Add a few lines first; a short passage works best.")
        else:
            try:
                with st.spinner("Preparing your narration…"):
                    st.session_state.audio = generate_audio(text, language)
            except Exception as exc:
                st.error(f"Audio is unavailable right now. Your text is still here. ({exc})")
    if st.session_state.get("audio"):
        st.audio(st.session_state.audio, format="audio/mp3")
        st.download_button("Save audio", st.session_state.audio, file_name="heritage-guide.mp3", mime="audio/mpeg")


def _render_account() -> None:
    _render_header(
        "A guide that feels like yours.",
        "Sign in to your account, or keep exploring as a guest. Your location and itinerary remain in this session.",
        "YOUR ACCOUNT",
    )
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        with st.container(border=True):
            st.markdown("### Account sign-in isn’t configured yet")
            st.write(
                "The companion is ready to connect to Supabase Auth. Add your project URL "
                "and public anon/publishable key to `.env` (or your deployment environment) "
                "to enable email and Google sign-in."
            )
            st.code(
                "SUPABASE_URL=https://your-project.supabase.co\n"
                "SUPABASE_ANON_KEY=your-public-anon-or-publishable-key\n"
                f"APP_URL={APP_URL}",
                language="text",
            )
            st.caption(
                "Never use a Supabase service-role key here. Guests can continue using every "
                "current companion feature without an account."
            )
        return

    auth_state = auth_component(
        supabase_url=SUPABASE_URL,
        anon_key=SUPABASE_ANON_KEY,
        redirect_url=APP_URL,
        key="heritage_auth_component",
        default=None,
        height=520,
        scrolling=False,
    )
    if isinstance(auth_state, dict):
        if auth_state.get("status") == "error":
            st.warning(auth_state.get("message", "Account status is temporarily unavailable."))
        oauth_url = auth_state.get("oauth_url")
        if auth_state.get("status") == "oauth_ready" and isinstance(oauth_url, str):
            provider_url = urlparse(SUPABASE_URL)
            candidate_url = urlparse(oauth_url)
            if (
                candidate_url.scheme == provider_url.scheme
                and candidate_url.hostname == provider_url.hostname
                and candidate_url.port == provider_url.port
                and candidate_url.path == "/auth/v1/authorize"
            ):
                st.link_button("Continue with Google", oauth_url, use_container_width=True)
            else:
                st.error("Google sign-in returned an unexpected destination. Please try again.")
        user = auth_state.get("user")
        if isinstance(user, dict) and user.get("email"):
            st.caption(f"Signed in as {user['email']}.")
    st.caption("Prefer not to create an account? All companion features remain available to guests.")


with st.container():
    st.markdown(
        """
        <div class="masthead">
            <div class="brand-lockup">
                <div class="brand-mark">H</div>
                <div>
                    <div class="brand-name">Heritage Companion</div>
                    <div class="brand-note">A thoughtful guide to place</div>
                </div>
            </div>
            <div class="brand-note">FIELD GUIDE · INDIA</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with st.expander("Location & preferences", expanded=False):
    settings_left, settings_right = st.columns([1, 1])
    with settings_left:
        city = st.text_input("Destination", key="city", help="Used for weather and nearby search.")
        language = st.selectbox("Guide language", ["English", "Tamil", "Hindi"], key="language")
        current_city_sites = [
            site["name"] for site in load_heritage_sites()
            if site.get("city", "").casefold() == city.split(",")[0].strip().casefold()
        ]
        current_site = st.selectbox(
            "I’m at this site",
            ["Not selected"] + current_city_sites,
            key="current_site",
            help="The site you select is used as context; it does not share your exact location.",
        )
    with settings_right:
        st.caption("Location is optional. Coordinates are used for nearby estimates and aren’t saved to a profile.")
        browser_location = browser_location_component(
            key="browser_location_component",
            default=None,
        )
        if isinstance(browser_location, dict):
            st.session_state.browser_location = browser_location
        location_fix = st.session_state.get("browser_location")
        latitude_text = st.text_input("Latitude", key="latitude", placeholder="e.g. 13.0336")
        longitude_text = st.text_input("Longitude", key="longitude", placeholder="e.g. 80.2699")
        delay_enabled = st.checkbox("Add a reported transit delay", key="delay_enabled")
        delay_minutes = (
            float(st.number_input("Delay in minutes", min_value=0, max_value=180, value=0, step=5))
            if delay_enabled
            else None
        )
        if bool(latitude_text.strip()) != bool(longitude_text.strip()):
            st.caption("Enter both coordinates. Destination-based context will be used until then.")
        try:
            latitude = float(latitude_text) if latitude_text.strip() else None
            longitude = float(longitude_text) if longitude_text.strip() else None
            if latitude is not None and not -90 <= latitude <= 90:
                raise ValueError("Latitude must be between −90 and 90.")
            if longitude is not None and not -180 <= longitude <= 180:
                raise ValueError("Longitude must be between −180 and 180.")
            if bool(latitude_text.strip()) != bool(longitude_text.strip()):
                latitude = longitude = None
            if latitude is None and longitude is None and isinstance(location_fix, dict):
                latitude = float(location_fix["latitude"])
                longitude = float(location_fix["longitude"])
        except ValueError as exc:
            latitude = longitude = None
            st.warning(f"{exc} Showing destination context instead.")
        if location_fix and latitude is not None and longitude is not None:
            accuracy = location_fix.get("accuracy")
            accuracy_text = f" · ±{accuracy:.0f} m" if isinstance(accuracy, (int, float)) else ""
            st.caption(f"Using your browser location for this session{accuracy_text}. Manual coordinates take priority.")

page = st.pills(
    "Main navigation",
    NAV_ITEMS,
    key="nav_page",
    label_visibility="collapsed",
)
page = page or "Today"

live_context_panel(
    city,
    latitude,
    longitude,
    delay_minutes,
    None if current_site == "Not selected" else current_site,
)

if page == "Today":
    _render_today(None if current_site == "Not selected" else current_site)
elif page == "Nearby":
    _render_nearby(city)
elif page == "Guide":
    _render_guide(language)
elif page == "Scan":
    _render_scan(city, language, latitude, longitude)
elif page == "Stickers":
    _render_stickers()
elif page == "Plan":
    _render_plan(city, latitude, longitude, delay_minutes)
elif page == "Weather":
    _render_weather()
elif page == "Audio":
    _render_audio(language)
elif page == "Account":
    _render_account()

st.divider()
st.caption("Heritage Companion · Local context is indicative. Confirm access, hours, and conditions with the site.")
