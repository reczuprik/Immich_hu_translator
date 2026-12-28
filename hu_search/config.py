"""Settings, read from environment variables. The default limits are the table in ADR-0002, point 3."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields

PREFIX = 'HU_SEARCH_'


@dataclass(frozen=True)
class Settings:
    ml_url: str  # the real Immich machine learning service
    host: str = '0.0.0.0'
    port: int = 3003
    model_dir: str = 'models'  # made by scripts/prepare_model.py
    text_limit: float = 4  # text handling, start and queue included
    connect_limit: float = 3  # connecting to Immich ML
    search_limit: float = 30  # Immich ML answers a search
    photo_limit: float = 240  # Immich ML answers a photo (or anything else)
    freeze_limit: float = 20  # main process frozen
    failure_pause: float = 60  # no new try after the translator failed
    idle_limit: float = 300  # no search: the translator is ended to free its memory


def from_env(env: Mapping[str, str]) -> Settings:
    """A wrong value raises ValueError: a limit of 0 or less would mean no limit at all."""
    values = {}
    for field in fields(Settings):
        name = PREFIX + field.name.upper()
        if name in env:
            values[field.name] = field.type(env[name])
            if field.type is float and not (math.isfinite(values[field.name]) and values[field.name] > 0):
                raise ValueError(f'{name} must be a number above 0')
    if not values.get('ml_url', '').startswith(('http://', 'https://')):
        raise ValueError(f'{PREFIX}ML_URL must be set to the http(s) address of Immich machine learning')
    return Settings(**values)
