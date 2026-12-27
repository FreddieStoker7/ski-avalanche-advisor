import pytest
from pydantic import ValidationError

from ski_avalanche_warning_app.meteofrance import MeteoFranceSettings

FAKE_KEY = "test-key-not-real-123"


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test sees a key from the shell. Every test passes _env_file, so .env is never read."""
    monkeypatch.delenv("METEOFRANCE_API_KEY", raising=False)


def test_your_turn_4_key_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("METEOFRANCE_API_KEY", FAKE_KEY)
    assert MeteoFranceSettings(_env_file=None).api_key.get_secret_value() == FAKE_KEY


def test_your_turn_4_key_from_an_env_file(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text(f"METEOFRANCE_API_KEY={FAKE_KEY}\nSOMETHING_ELSE=1\n")
    assert MeteoFranceSettings(_env_file=env).api_key.get_secret_value() == FAKE_KEY


def test_your_turn_4_key_given_directly() -> None:
    assert MeteoFranceSettings(api_key=FAKE_KEY, _env_file=None).api_key.get_secret_value() == FAKE_KEY


def test_your_turn_4_key_hidden_when_printed() -> None:
    settings = MeteoFranceSettings(api_key=FAKE_KEY, _env_file=None)
    for shown in (repr(settings), str(settings), settings.model_dump_json()):
        assert FAKE_KEY not in shown


@pytest.mark.parametrize("contents", ["", "METEOFRANCE_API_KEY=\n"])
def test_your_turn_4_missing_or_empty_key_refused(tmp_path, contents: str) -> None:
    env = tmp_path / ".env"
    env.write_text(contents)
    with pytest.raises(ValidationError):
        MeteoFranceSettings(_env_file=env)
