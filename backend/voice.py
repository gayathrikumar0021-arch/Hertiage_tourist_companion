
from gtts import gTTS
from io import BytesIO


def generate_audio(text, language="English"):

    languages = {
        "English": "en",
        "Tamil": "ta",
        "Hindi": "hi"
    }

    audio = BytesIO()

    tts = gTTS(
        text=text,
        lang=languages.get(language, "en")
    )

    tts.write_to_fp(audio)

    audio.seek(0)

    return audio.getvalue()
