"""Fetch the Oisans bulletin currently in force from Météo-France's live API.

The API key is only ever read from the environment or a local .env file (which
git and Docker ignore). It never appears in code, logs or error messages.
"""

from pydantic_settings import BaseSettings


class MeteoFranceSettings(BaseSettings):
    """Your turn 4 (see the plan, Task 10): read METEOFRANCE_API_KEY from the environment or .env, and keep it hidden."""
