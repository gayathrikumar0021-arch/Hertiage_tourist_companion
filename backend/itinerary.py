
from backend.vision import get_client, MODEL


def plan_trip(city, days, interests, language):

    client = get_client()

    prompt = f"""
    You are an Indian heritage travel planner.

    Destination: {city}
    Duration: {days} days
    Interests: {interests}
    Language: {language}

    Create a practical day-by-day itinerary.

    Include:
    - Morning activities
    - Afternoon activities
    - Evening activities
    - Historical attractions
    - Cultural experiences
    - Local food suggestions
    - General travel recommendations

    Do not invent exact prices, travel times,
    opening hours or reservation availability.

    Clearly mention information that requires
    verification before travelling.
    """

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt
    )

    return response.text or "Unable to generate itinerary."
