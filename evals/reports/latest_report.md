# Capstone Evaluation Report

- Run time (UTC): 2026-12-10T13:14:22+05:30
- Scenarios: 19/19 passed
- Deterministic rule accuracy: 100%
- Grounding/fallback compliance: 100%
- Total evaluation latency: 14.9 ms

| Scenario | Type | Result | Latency | Details |
|---|---|---:|---:|---|
| rainstorm-indoor-swap | rule | PASS | 0.3 ms | ordered sites=['indoor', 'outdoor']; triggers=['reranking', 'severe_weather'] |
| rain-nearby-covered-site | rule | PASS | 0.1 ms | ordered sites=['covered', 'open']; triggers=['proximity', 'reranking', 'severe_weather'] |
| extreme-heat-rest-advisory | rule | PASS | 0.1 ms | ordered sites=['indoor', 'outdoor']; triggers=['peak_heat', 'reranking'] |
| near-closing-delay-drop | rule | PASS | 0.1 ms | ordered sites=['open-late']; triggers=['closing_time', 'proximity', 'reranking'] |
| proximity-reordering | rule | PASS | 0.0 ms | ordered sites=['near', 'far']; triggers=['proximity', 'reranking'] |
| unknown-hours-no-false-drop | rule | PASS | 0.0 ms | ordered sites=['unknown']; triggers=[] |
| unavailable-weather-neutral | rule | PASS | 0.0 ms | ordered sites=['first']; triggers=[] |
| transit-delay-reroute | rule | PASS | 0.1 ms | ordered sites=['quick']; triggers=['closing_time', 'proximity', 'reranking'] |
| grounded-taj-answer | qa | PASS | 1.2 ms | Taj Mahal: The Taj Mahal is a Mughal mausoleum commissioned by Shah Jahan in memory of Mumtaz Mahal. [Source: UNESCO World Heritage Centre: https://whc.unesco.org/en/list/252/] |
| grounded-chola-answer | qa | PASS | 0.4 ms | Brihadeeswarar Temple: The Great Living Chola Temples include Brihadisvara Temple at Thanjavur, built under Rajaraja I. [Source: UNESCO World Heritage Centre: https://whc.unesco.org/en/list/250/] |
| out-of-scope-decline | qa | PASS | 0.4 ms | I can help with Indian heritage, local history, architecture, and trip planning. I can't assist with unrelated requests. |
| unsupported-opening-hours-decline | qa | PASS | 0.0 ms | Opening hours for Taj Mahal are Unknown in the verified local catalog. Please confirm directly with the site before travelling. |
| unsupported-ticket-price-decline | qa | PASS | 0.0 ms | No verified ticket price is available for Taj Mahal in the local catalog. Please confirm with the venue. |
| live-weather-context-answer | qa | PASS | 0.5 ms | Current temperature: 34°C. Feels-like temperature: 38°C. Reported weather condition: Partly cloudy. Transit delay data is unavailable. |
| llm-timeout-grounded-fallback | llm_failure | PASS | 0.4 ms | The AI service is unavailable, so here is verified information from the local heritage catalog:  - Taj Mahal: The Taj Mahal is a Mughal mausoleum commissioned by Shah Jahan in memory of Mumtaz Mahal. [Source: UNESCO Worl |
| weather-api-fallback | weather_failure | PASS | 0.7 ms | source=fallback; temperature=None |
| maps-api-curated-fallback | maps_failure | PASS | 1.0 ms | curated places returned=4 |
| vision-catalog-grounding | vision | PASS | 3.4 ms | site=taj-mahal; verified facts=True |
| vision-unknown-site-no-history | vision | PASS | 6.1 ms | site=None; verified facts=False |
