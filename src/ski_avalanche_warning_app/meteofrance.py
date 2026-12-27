"""Fetch the Oisans bulletin currently in force from Météo-France's live API.

The API key is only ever read from the environment or a local .env file (which
git and Docker ignore). It never appears in code, logs or error messages.
"""

import httpx
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from ski_avalanche_warning_app.bulletin import OISANS_MASSIF_ID

LIVE_BULLETIN_URL = "https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA"
TIMEOUT_S = 30


class MeteoFranceSettings(BaseSettings):
    """Settings for the live API: the key, from METEOFRANCE_API_KEY or a local .env file."""

    model_config = SettingsConfigDict(env_prefix="METEOFRANCE_", env_file=".env", extra="ignore")

    # SecretStr prints as **********; get_secret_value() gives the real key.
    # min_length=1 refuses the empty value copied from .env.example.
    api_key: SecretStr = Field(min_length=1)


class LiveFetchError(Exception):
    """The live bulletin could not be fetched. Messages never contain the key or the reply."""


def fetch_live_bulletin(
    settings: MeteoFranceSettings, *, transport: httpx.BaseTransport | None = None
) -> bytes:
    """Fetch the Oisans bulletin currently in force, as XML bytes. The caller parses it.

    transport is for tests, which pass an httpx.MockTransport instead of the network.
    """
    params = {"id-massif": str(OISANS_MASSIF_ID), "format": "xml"}
    headers = {"apikey": settings.api_key.get_secret_value()}
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT_S) as client:
            response = client.get(LIVE_BULLETIN_URL, params=params, headers=headers)
    except httpx.TimeoutException as err:
        raise LiveFetchError(f"Météo-France API timed out after {TIMEOUT_S} s.") from err
    except httpx.HTTPError as err:
        raise LiveFetchError(f"Could not reach the Météo-France API ({type(err).__name__}).") from err

    status = response.status_code
    if status == 200:
        return response.content
    if status in (401, 403):
        raise LiveFetchError(
            f"Météo-France refused the API key (HTTP {status}): key missing, wrong or expired."
        )
    if status == 404:
        raise LiveFetchError("Météo-France has no Oisans bulletin currently in force (HTTP 404).")
    raise LiveFetchError(f"Météo-France API returned HTTP {status}.")
