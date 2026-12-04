
import html
import sys
from pathlib import Path

import streamlit as st
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.vision import identify_monument
from backend.chatbot import ask_guide
from backend.voice import generate_audio
from backend.weather import get_weather
from backend.maps import get_nearby_places
from backend.itinerary import plan_trip


INDIAN_STATES_AND_UTS = [
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
]


st.set_page_config(
    page_title="Heritage Companion",
    page_icon="🏛️",
    layout="wide"
)

css = ROOT / "frontend" / "styles.css"

if css.exists():
    st.markdown(
        f"<style>{css.read_text(encoding='utf-8')}</style>",
        unsafe_allow_html=True
    )


# Session state
if "messages" not in st.session_state:
    st.session_state.messages = []

if "heritage_result" not in st.session_state:
    st.session_state.heritage_result = ""

if "page" not in st.session_state:
    st.session_state.page = "Home"


def page_header(title, subtitle, label):
    st.markdown(
        f"""
        <div class="page-header">
            <div>
                <div class="page-badge">{label}</div>
                <h1>{title}</h1>
                <p>{subtitle}</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


def set_pending_question(question):
    st.session_state.pending_chat_question = question


# Navigation
with st.sidebar:
    st.markdown(
        """
        <div class="sidebar-brand">
            <div class="sidebar-brand-mark">H</div>
            <div>
                <h1>Heritage Companion</h1>
                <p>Explore · Discover · Experience</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    language = st.selectbox(
        "🌐 Language",
        ["English", "Tamil", "Hindi"]
    )

    city = st.text_input(
        "📍 Your destination",
        value="Chennai"
    )

    st.markdown('<div class="sidebar-label">YOUR COMPANION</div>', unsafe_allow_html=True)
    navigation_icons = {
        "Home": "⌂",
        "Scan Monument": "◉",
        "Ask AI Guide": "✳",
        "Audio Guide": "♫",
        "Explore Nearby": "⌖",
        "Live Weather": "☼",
        "Trip Planner": "↗",
    }

    page = st.radio(
        "Navigation",
        list(navigation_icons),
        format_func=lambda item: f"{navigation_icons[item]}   {item}",
        label_visibility="collapsed",
        key="page"
    )

    st.divider()
    st.markdown(
        """
        <div class="sidebar-footer">
            <span class="status-dot"></span>
            <span>Ready for discovery</span>
        </div>
        """,
        unsafe_allow_html=True
    )
    st.caption("HERITAGE COMPANION · V2.0")


# HOME
if page == "Home":

    st.markdown("""
    <div class="hero">
        <div class="hero-badge"><span class="hero-badge-dot"></span> YOUR PERSONAL HERITAGE GUIDE</div>
        <h1>Go beyond the landmark.<br>Find the story.</h1>
        <p>Discover India's living heritage with thoughtful guides, local context, and journeys made around you.</p>
        <div class="hero-note"><span>✦</span> A more meaningful way to explore</div>
    </div>
    <div class="hero-stats">
        <div class="hero-stat">
            <div class="hero-stat-icon">🏛️</div>
            <div><strong>Smart discovery</strong><span>Scan monuments instantly</span></div>
        </div>
        <div class="hero-stat">
            <div class="hero-stat-icon">🌍</div>
            <div><strong>Local insights</strong><span>Weather and nearby places</span></div>
        </div>
        <div class="hero-stat">
            <div class="hero-stat-icon">🎧</div>
            <div><strong>Immersive journeys</strong><span>Guides in your language</span></div>
        </div>
    </div>
    <div class="section-heading">
        <div>
            <span class="section-eyebrow">START EXPLORING</span>
            <h2>Choose your experience</h2>
        </div>
        <p>One companion for every part of your journey.</p>
    </div>
    """, unsafe_allow_html=True)

    features = [
        ("◉", "Smart Scan",
         "Identify historical monuments.",
         "Scan Monument"),

        ("✳", "AI Tourist Guide",
         "Ask questions about history and culture.",
         "Ask AI Guide"),

        ("♫", "Audio Tours",
         "Listen in your preferred language.",
         "Audio Guide"),

        ("⌖", "Nearby Heritage",
         "Explore historic places around a city.",
         "Explore Nearby"),

        ("☼", "Live Weather",
         "Get current weather information.",
         "Live Weather"),

        ("↗", "Trip Planner",
         "Create a personalized itinerary.",
         "Trip Planner")
    ]

    def navigate(destination):
        st.session_state.page = destination

    cols = st.columns(3)

    for i, (icon, title, desc, destination) in enumerate(features):

        with cols[i % 3]:

            st.markdown(
                f"""
                <div class="feature-card">
                    <div class="feature-card-top">
                        <div class="feature-icon">{icon}</div>
                        <span class="feature-index">0{i + 1} / 06</span>
                    </div>
                    <h3>{title}</h3>
                    <p>{desc}</p>
                </div>
                """,
                unsafe_allow_html=True
            )

            st.button(
                "Explore",
                key=f"feature_{i}",
                on_click=navigate,
                args=(destination,)
            )


# SCAN MONUMENT
elif page == "Scan Monument":
    page_header("Smart Monument Scanner", "Identify landmarks and uncover their history.", "Visual discovery")

    image = None
    name = ""

    input_col, preview_col = st.columns([1, 1], gap="large")
    with input_col:
        with st.container(border=True):
            st.markdown("### 1 · Add a landmark")
            mode = st.radio(
                "Choose how to start",
                ["Upload Image", "Camera", "Search by Name"],
                horizontal=True
            )

            if mode == "Upload Image":
                image = st.file_uploader(
                    "Choose a clear monument photo",
                    type=["jpg", "jpeg", "png"],
                    help="A front-facing image in good light gives the best result."
                )
            elif mode == "Camera":
                image = st.camera_input("Take a photo")
            else:
                name = st.text_input("Monument name", placeholder="e.g. Brihadeeswarar Temple")

            if st.button("Identify Monument", use_container_width=True):
                if not image and not name.strip():
                    st.warning("Add a photo or enter a monument name to continue.")
                else:
                    try:
                        with st.spinner("Reading the architecture and history..."):
                            st.session_state.heritage_result = identify_monument(
                                image_bytes=image.getvalue() if image else None,
                                mime_type=image.type if image else "image/jpeg",
                                language=language,
                                location=city,
                                monument_name=name
                            )
                    except Exception as e:
                        st.error(str(e))

    with preview_col:
        with st.container(border=True):
            st.markdown("### 2 · Preview")
            if image:
                st.image(image, use_container_width=True)
            else:
                st.markdown(
                    """
                    <div class="scanner-empty">
                        <div class="scanner-empty-icon">◉</div>
                        <strong>Your landmark will appear here</strong>
                        <span>Upload a photo, take one, or search by name.</span>
                    </div>
                    """,
                    unsafe_allow_html=True
                )

    if st.session_state.heritage_result:
        with st.container(border=True):
            st.markdown("### Your heritage brief")
            st.markdown(st.session_state.heritage_result)
            st.caption("AI-generated information. Historical verification is pending.")


# AI CHATBOT
elif page == "Ask AI Guide":
    page_header("AI Tourist Guide", "Ask about monuments, culture and history.", "Conversation")

    if not st.session_state.messages:
        st.markdown(
            """
            <div class="chat-welcome">
                <div class="chat-welcome-icon">✳</div>
                <div>
                    <span class="section-eyebrow">YOUR LOCAL STORYTELLER</span>
                    <h2>Where would you like to begin?</h2>
                    <p>Ask about a place, its history, architecture, or the culture around it.</p>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )
        suggestions = [
            "What makes Dravidian temple architecture unique?",
            "Tell me a story about Madurai",
            "What should I notice at a heritage site?"
        ]
        suggestion_cols = st.columns(3)
        for index, suggestion in enumerate(suggestions):
            with suggestion_cols[index]:
                st.button(
                    suggestion,
                    key=f"chat_suggestion_{index}",
                    on_click=set_pending_question,
                    args=(suggestion,),
                    use_container_width=True
                )

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    question = st.chat_input("Ask your heritage guide...")
    if not question and st.session_state.get("pending_chat_question"):
        question = st.session_state.pop("pending_chat_question")

    if question:

        st.session_state.messages.append({
            "role": "user",
            "content": question
        })

        with st.chat_message("user"):
            st.write(question)

        with st.chat_message("assistant"):

            try:

                with st.spinner("Thinking..."):

                    answer = ask_guide(
                        question,
                        language,
                        st.session_state.messages[-8:]
                    )

                st.markdown(answer)

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": answer
                })

            except Exception as e:
                st.error(str(e))


# AUDIO GUIDE
elif page == "Audio Guide":
    page_header("Multilingual Audio Guide", "Turn heritage stories into natural narration.", "Listen")

    text = st.text_area(
        "Enter text in your selected language",
        value=st.session_state.heritage_result,
        height=250
    )

    if st.button("Generate Audio"):

        if not text.strip():

            st.warning("Enter text first.")

        else:

            try:

                with st.spinner("Generating narration..."):

                    st.session_state.audio = generate_audio(
                        text,
                        language
                    )

            except Exception as e:
                st.error(str(e))

    if "audio" in st.session_state:

        st.audio(
            st.session_state.audio,
            format="audio/mp3"
        )

        st.download_button(
            "Download Audio Guide",
            st.session_state.audio,
            file_name="heritage_guide.mp3",
            mime="audio/mpeg"
        )


# NEARBY ATTRACTIONS
elif page == "Explore Nearby":
    page_header("Explore Nearby Heritage", "Find remarkable places around your destination.", "Local discovery")

    destination_col, state_col = st.columns([1.2, 1], gap="medium")
    with destination_col:
        nearby_city = st.text_input(
            "District, town, or city",
            value=city,
            key="nearby_city",
            placeholder="For example, Tenkasi"
        )
    with state_col:
        nearby_state = st.selectbox(
            "State or union territory",
            INDIAN_STATES_AND_UTS,
            index=INDIAN_STATES_AND_UTS.index("Tamil Nadu"),
            key="nearby_state"
        )

    radius_col, action_col = st.columns([1, 3], vertical_alignment="bottom")
    with radius_col:
        radius_km = st.slider(
            "Search radius",
            min_value=5,
            max_value=50,
            value=20,
            step=5,
            format="%d km",
            key="nearby_radius"
        )
    with action_col:
        find_places = st.button("Find Heritage Places", use_container_width=True)

    location_query = f"{nearby_city.strip()}, {nearby_state}, India"
    search_failed = False

    if find_places:
        st.session_state.places = []
        if not nearby_city.strip():
            st.warning("Enter a district, town, or city to search.")
        else:
            with st.spinner(f"Searching heritage sites around {nearby_city}, {nearby_state}..."):
                try:
                    st.session_state.places = get_nearby_places(
                        location_query,
                        radius_km=radius_km
                    )
                    st.session_state.places_city = f"{nearby_city}, {nearby_state}"
                except Exception as e:
                    search_failed = True
                    st.error(f"Discovery could not be completed: {e}")

    places = st.session_state.get("places", [])

    if find_places and not places and not search_failed and nearby_city.strip():
        st.info(
            f"No mapped heritage places were found within {radius_km} km of "
            f"{nearby_city}, {nearby_state}. Try a larger search radius or check the district spelling."
        )

    if places:
        df = pd.DataFrame(places)
        category_options = ["All"] + sorted(
            {str(place_type).replace("_", " ").title() for place_type in df["type"].fillna("heritage").unique()}
        )
        category = st.pills("Filter by place type", category_options, default="All")

        filtered_df = df.copy()
        if category != "All":
            filtered_df = df[
                df["type"].fillna("heritage").astype(str).str.replace("_", " ").str.title() == category
            ]

        result_col, map_col = st.columns([1.35, 1], gap="large")

        with result_col:
            st.metric("Heritage places found", len(filtered_df))
            for _, place in filtered_df.head(8).iterrows():
                place_type = html.escape(str(place["type"]).replace("_", " ").title())
                distance = place.get("distance_km")
                distance_text = f"{distance:.1f} km away" if pd.notna(distance) else "Nearby"
                description = html.escape(
                    str(place.get("description") or "Explore this heritage place during your visit.")
                )
                place_name = html.escape(str(place["name"]))
                st.markdown(
                    f"""
                    <div class="place-card">
                        <div class="place-card-type">{place_type}</div>
                        <h3>{place_name}</h3>
                        <p>{description}</p>
                        <div class="place-card-distance">📍 {distance_text}</div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )

        with map_col:
            if not filtered_df.empty:
                st.map(
                    filtered_df,
                    latitude="latitude",
                    longitude="longitude",
                    zoom=11,
                    use_container_width=True
                )
            st.caption(f"Places around {st.session_state.get('places_city', nearby_city)}")
            st.caption("Heritage listings: Wikidata · Map tiles: OpenStreetMap")


# LIVE WEATHER
elif page == "Live Weather":
    page_header("Live Weather Dashboard", "Plan your visit with destination conditions.", "Travel conditions")

    st.write(f"Destination: {city}")

    if st.button("Refresh Weather"):

        try:

            with st.spinner("Fetching weather..."):

                st.session_state.weather = get_weather(city)

        except Exception as e:
            st.error(str(e))

    weather = st.session_state.get("weather")

    if weather:

        st.subheader(
            f"{weather['city']}, {weather['country']}"
        )

        if weather.get("source") == "fallback":
            st.info("Live weather is temporarily unavailable. Showing location coordinates and offline guidance.")

        a, b, c, d = st.columns(4)

        a.metric("Temperature", f"{weather['temperature']} °C" if weather['temperature'] is not None else "Unavailable")
        b.metric("Humidity", f"{weather['humidity']}%" if weather['humidity'] is not None else "Unavailable")
        c.metric("Feels like", f"{weather['feels_like']} °C" if weather['feels_like'] is not None else "Unavailable")
        d.metric("Wind speed", f"{weather['wind']} km/h" if weather['wind'] is not None else "Unavailable")

        st.caption(
            f"Weather data time: {weather['updated']}"
        )

        st.caption("Source: Open-Meteo")


# TRIP PLANNER
elif page == "Trip Planner":
    page_header("Smart Heritage Trip Planner", "Build a focused itinerary around your interests.", "Journey builder")

    settings_col, itinerary_col = st.columns([0.85, 1.15], gap="large")
    with settings_col:
        with st.container(border=True):
            st.markdown("### Your trip")
            destination = st.text_input("Travel destination", value=city)
            days = st.slider("Trip duration", 1, 7, 2)
            interests = st.multiselect(
                "What are you interested in?",
                [
                    "Temples",
                    "Architecture",
                    "Museums",
                    "History",
                    "Culture",
                    "Local Food",
                    "Photography"
                ],
                default=["History", "Architecture"]
            )

            if st.button("Build my itinerary", use_container_width=True):
                try:
                    with st.spinner("Curating your journey..."):
                        st.session_state.itinerary = plan_trip(
                            destination,
                            days,
                            interests,
                            language
                        )
                except Exception as e:
                    st.error(str(e))

    with itinerary_col:
        with st.container(border=True):
            st.markdown("### Your itinerary")
            if "itinerary" in st.session_state:
                st.markdown(st.session_state.itinerary)
                st.download_button(
                    "Download itinerary",
                    st.session_state.itinerary,
                    file_name="heritage_trip.txt"
                )
            else:
                st.markdown(
                    """
                    <div class="itinerary-empty">
                        <div class="itinerary-empty-mark">↗</div>
                        <strong>A thoughtful journey starts here</strong>
                        <span>Choose your destination and interests. Your day-by-day plan will appear in this space.</span>
                    </div>
                    """,
                    unsafe_allow_html=True
                )


st.divider()

st.caption(
    "Heritage Companion V2.0 | "
    "Multimodal GenAI Cultural Tourism Platform"
)
