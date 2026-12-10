import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types


logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


class GeminiServiceError(RuntimeError):
    """A user-safe error raised when the configured Gemini service is unavailable."""


def get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise GeminiServiceError("GEMINI_API_KEY is not configured.")
    try:
        timeout_ms = max(1000, int(os.getenv("GEMINI_TIMEOUT_MS", "20000")))
    except ValueError as exc:
        raise GeminiServiceError("GEMINI_TIMEOUT_MS must be an integer.") from exc
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )


def stream_text(
    contents: Any,
    model: str | None = None,
    config: types.GenerateContentConfig | None = None,
) -> Iterator[str]:
    """Yield generated text chunks and expose provider failures to the caller."""
    try:
        client = get_client()
        response_stream = client.models.generate_content_stream(
            model=model or MODEL,
            contents=contents,
            config=config,
        )
        received_text = False
        for response in response_stream:
            text = response.text
            if text:
                received_text = True
                yield text
        if not received_text:
            raise GeminiServiceError("Gemini returned an empty response.")
    except GeminiServiceError:
        raise
    except Exception as exc:
        logger.warning("Gemini streaming request failed: %s", exc)
        raise GeminiServiceError(
            "The AI service is temporarily unavailable."
        ) from exc


def generate_text(
    contents: Any,
    model: str | None = None,
    config: types.GenerateContentConfig | None = None,
) -> str:
    return "".join(stream_text(contents, model=model, config=config))
