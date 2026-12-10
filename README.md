# Heritage Tourist Companion

A Streamlit heritage-tourism companion with deterministic live itinerary rules, a locally grounded AI guide, camera-based visual analysis, weather context, and repeatable offline evaluations.

## Architecture

```mermaid
flowchart TD
    Visitor[Visitor: city, GPS, chat, camera] --> UI[Streamlit UI]
    UI --> Account[Optional account component]
    Account --> Auth[Supabase Auth: email, reset, Google PKCE]
    UI --> Telemetry[60-second telemetry fragment]
    Telemetry --> Weather[Open-Meteo weather and geocoding]
    Telemetry --> Context[LiveContext: time, weather, transit, distance]
    UI --> Rules[Deterministic rules engine]
    UI --> Passport[Heritage e-sticker passport]
    Passport --> Wikidata[Nearby Wikidata heritage search]
    Passport --> VisitCheck[Fresh GPS + consented Gemini photo check]
    Passport --> LocalStorage[Browser-local sticker collection]
    Context --> Rules
    Catalog[(data/heritage.json)] --> Rules
    Rules --> Itinerary[Adjusted itinerary + rule_triggers]
    Catalog --> Chat[Grounded chatbot]
    Context --> Chat
    Chat --> Gemini[Gemini streaming service]
    Gemini --> Chat
    UI --> Vision[Camera/image analysis]
    Catalog --> Vision
    Vision --> Gemini
    Cases[(data/eval_cases.json)] --> Evals[evals/run_evals.py]
    Rules --> Evals
    Chat --> Evals
    Evals --> Report[evals/reports/latest_report.md]
```

### Runtime data flow

1. The UI refreshes weather and destination telemetry in a Streamlit fragment, so periodic refreshes do not reset the conversation.
2. `LiveContext` combines optional visitor coordinates, local timestamp, current weather response, a reported transit delay (if entered), and catalog-site distances.
3. `backend.rules_engine.apply_live_rules` produces a ranked itinerary and an auditable list of rule triggers. `backend.itinerary.build_live_itinerary` exposes that result to the UI.
4. The guide selects local catalog facts and sends those facts plus active context to Gemini. If Gemini is unavailable, the response falls back to those verified catalog facts or declines.
5. Camera analysis returns structured catalog facts and visual analysis as separate fields; visual matching is never treated as proof of identity.

## Setup

Use Python 3.10 or later. From PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GEMINI_API_KEY` in `.env` to enable AI chat and image analysis. The API key is optional for deterministic itinerary, weather, and nearby-site features. `.env` is ignored by git.

Environment variables:

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `GEMINI_API_KEY` | For AI chat/vision | None | Google Gemini API key |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Gemini generation model |
| `GEMINI_TIMEOUT_MS` | No | `20000` | Gemini HTTP request timeout in milliseconds (minimum 1000) |
| `SUPABASE_URL` | For accounts | None | Supabase project URL |
| `SUPABASE_ANON_KEY` | For accounts | None | Public anon/publishable key; never put a service-role key here |
| `APP_URL` | No | `http://localhost:8501` | App callback URL used by email confirmation, password recovery, and Google sign-in |

### Optional accounts

1. Create a Supabase project, then add its project URL and **public anon/publishable key** to `.env`. Account access stays disabled until both values are present; all companion features remain available to guests.
2. In Supabase Auth, enable email/password sign-in. Configure the site URL and redirect allowlist to include `http://localhost:8501` during development and your deployed HTTPS app URL in production.
3. To enable Google sign-in, create a Google OAuth web client and add `https://<project-ref>.supabase.co/auth/v1/callback` as its authorized redirect URI. In Supabase Auth → Providers → Google, enable the provider and enter the Google client ID and secret. Keep the secret in Supabase, not in `.env` or browser code. Add `APP_URL` to Supabase's redirect allowlist as in step 2. The account page shows the exact Google callback URI and enables the button after it detects that both the provider and app redirect are configured. It uses Supabase JS with PKCE and stores the browser session through Supabase Auth; Streamlit receives only the user's ID and email, not access or refresh tokens. Email confirmation and password recovery links should be opened in the same browser profile that requested them.
4. For deployment, provide `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `APP_URL` through the host's environment/secrets settings. Never expose a Supabase service-role key in the browser or this app.

Email confirmation and password recovery links return to `APP_URL`; users need to allow that URL in Supabase's redirect settings. The auth component loads the pinned Supabase JS client from `esm.sh`, so browsers need access to that CDN as well as the Supabase project. The account page supports sign-up, sign-in, Google sign-in, reset-link requests, password updates, and sign-out. It does not claim to save itineraries or profiles; current trip preferences remain in the active app session.
The account page checks Supabase's public auth settings, only shows Google sign-in when that provider is enabled, and warns before sign-up or password reset if the app callback URL is not allowed.

Weather and geocoding use Open-Meteo; nearby discovery uses Wikidata. Neither requires an API key. The current repository does not include a live public-transit provider integration. Transit delay is explicitly marked unavailable unless the visitor enters a reported delay; no synthetic delay is presented as live.

Run the app:

```powershell
streamlit run frontend/app.py
```

Run the evaluation suite:

```powershell
python evals/run_evals.py
```

The evaluation runner uses deterministic inputs and simulated service failures. It does not call Gemini, Open-Meteo, or Wikidata during its test scenarios. The latest generated report is written to `evals/reports/latest_report.md`.

## Heritage catalog schema

Every object in `data/heritage.json` contains:

| Field | Type | Meaning |
|---|---|---|
| `id`, `name` | string | Stable identifier and display name |
| `lat`, `lon` | number | Site coordinates |
| `is_indoor` | boolean | Whether the venue is primarily sheltered/indoors |
| `opening_hours` | string | Curated hours, or `Unknown; verify locally` |
| `visit_mins` | integer | Indicative visit duration, not a venue guarantee |
| `crowd_peak_hours` | array | Known crowd windows; empty when not verified |
| `tags` | array of strings | Discovery and architectural tags |
| `historical_facts` | array of `{claim, source}` | Locally grounded facts and their source |

Opening hours and crowd windows are deliberately unknown/empty when not verified. Visit durations are planning estimates, not official guidance.

## Deterministic live rules

`backend/rules_engine.py` is independent of prompts and UI. Its `LiveContext` carries coordinates, a timestamp, weather data, transit delays, and site distances. The output is `(updated_itinerary, rule_triggers)`; each trigger has a rule name, affected site, action, and human-readable reason.

Rules currently use these explicit thresholds and weights:

| Rule | Deterministic behavior |
|---|---|
| Rain/storm | Activated by rain/storm wording, precipitation of at least 1 mm, or a supported WMO rain/storm code. Indoor sites receive +25; outdoor sites receive -25. An indoor site within 10 km receives an additional +10. |
| Peak heat | Activated at feels-like (or air) temperature of at least 35°C from 11:00 through 15:59 local time. Indoor sites receive +20, outdoor sites -18, and a hydration/rest advisory is logged. |
| Proximity | A site receives `max(0, 20 - 2 × distance_km)` points. Distances are calculated from coordinates unless a site-specific value is supplied. |
| Closing time | If a parseable closing time exists, drop the stop when current time + estimated travel + reported delay + suggested visit duration exceeds closing. Travel estimate is 10 minutes/km (6 km/h walking proxy); it is not a route-provider estimate. Unknown hours are never inferred. |
| Stable ordering | Original order contributes -5 points per rank; ties retain the original order. Changes and dropped stops are appended to `rule_triggers`. |

No separate covered-site attribute exists yet; `is_indoor` is the current sheltered-venue proxy. Rules cannot guarantee venue operations, road conditions, transit schedules, or safe travel; visitors should verify current information with local operators.

## Heritage e-sticker passport

The **Stickers** screen discovers heritage places within 10 km of the visitor's current browser GPS using Wikidata, combined with nearby entries from `data/heritage.json`. This supports discovery throughout India as visitors travel; it is not an exhaustive or official national register, and Wikidata coverage varies by place. If Wikidata is unavailable, nearby curated sites are shown when possible.

To unlock one downloadable SVG sticker per place:

1. Share a fresh browser GPS fix in India (up to 500 m reported accuracy).
2. Select a nearby site, upload a JPEG or PNG showing a person and that landmark, attest that you are visible, and consent to Gemini image review.
3. The app checks GPS proximity (within 350–750 m, based on GPS accuracy) and requires the visual model to confirm a person, a visible landmark, an exact candidate-site match, and at least 85% confidence.

This is an **AI-assisted visit check**, not identity verification or fraud-proof evidence. The app does not recognize or match faces; the user attests they are in the photo. The uploaded image is sent to Gemini only after consent and is not included in browser storage; provider handling is subject to Google's terms. Only sticker metadata is saved in browser local storage. Browser-local awards are editable by the user and are not server-verified or synced between devices. A configured Gemini API key is required to award a sticker.

Run the focused checks with:

```powershell
python -m unittest discover -s tests
```

## Evaluation results

Latest generated report: [`evals/reports/latest_report.md`](evals/reports/latest_report.md).

| Metric | Result |
|---|---:|
| Scenarios passed | 19 / 19 |
| Deterministic rule accuracy | 100% |
| Grounding and fallback compliance | 100% |
| Total scenario execution latency | 14.0 ms |

The scenarios cover rain swaps, peak heat, late arrival with transit delay, proximity boosts, unknown opening hours, grounded sourced answers, live weather context, out-of-scope declines, catalog-grounded vision, and simulated weather/maps/LLM failures. Latency is local evaluation runtime; it is not live provider latency.
