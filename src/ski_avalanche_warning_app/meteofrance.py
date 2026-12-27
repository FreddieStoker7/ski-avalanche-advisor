"""Fetch the Oisans bulletin currently in force from Météo-France's live API.

The API key is only ever read from the environment or a local .env file (which
git and Docker ignore). It never appears in code, logs or error messages.
"""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class MeteoFranceSettings(BaseSettings):
    """Settings for the live API: the key, from METEOFRANCE_API_KEY or a local .env file."""

    model_config = SettingsConfigDict(env_prefix="METEOFRANCE_", env_file=".env", extra="ignore")

    # SecretStr prints as **********; get_secret_value() gives the real key.
    # min_length=1 refuses the empty value copied from .env.example.
    api_key: SecretStr = Field(min_length=1)
