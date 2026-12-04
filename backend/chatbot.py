
from backend.vision import get_client, MODEL


def ask_guide(question, language="English", history=None):

    client = get_client()

    prompt = f"""
    You are Heritage Companion, a professional
    Indian cultural and heritage tourist guide.

    Answer in {language}.

    Your responsibilities:
    - Explain historical monuments.
    - Explain Indian culture and architecture.
    - Suggest heritage destinations.
    - Answer tourism-related questions.

    Rules:
    - Do not invent historical facts.
    - Do not invent ticket prices or opening hours.
    - Mention uncertainty when necessary.
    - Reject unrelated questions politely.
    - Do not claim to have live information.

    Previous conversation:
    {history or []}

    Tourist question:
    {question}
    """

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt
    )

    return response.text or "No response received."
