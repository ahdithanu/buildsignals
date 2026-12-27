"""Thin server-side ElevenLabs client factory.

The API key is a server-side secret. It is read from the environment via
``app.config`` (populated from ``.env`` / the deploy platform) and must never be
sent to the browser. Import this module only from backend code (routes/services),
never from anything bundled for the frontend.
"""
from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from app import config

if TYPE_CHECKING:  # avoid importing the SDK unless the client is actually used
    from elevenlabs import ElevenLabs


def is_elevenlabs_configured() -> bool:
    """Return True when an ElevenLabs API key is present in the environment."""
    return bool(config.ELEVENLABS_API_KEY)


@lru_cache(maxsize=1)
def get_elevenlabs_client() -> "ElevenLabs":
    """Return a cached, authenticated ElevenLabs client.

    Raises ``RuntimeError`` when no key is configured so callers fail loudly
    instead of issuing unauthenticated requests. The SDK is imported lazily so
    that merely importing this module stays cheap for code paths that never
    call ElevenLabs.
    """
    if not config.ELEVENLABS_API_KEY:
        raise RuntimeError(
            "ELEVENLABS_API_KEY is not set; configure it in the environment "
            "(see .env) before using the ElevenLabs client."
        )
    from elevenlabs import ElevenLabs

    return ElevenLabs(api_key=config.ELEVENLABS_API_KEY)
