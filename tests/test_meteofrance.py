import httpx
import pytest
from pydantic import ValidationError

from ski_avalanche_warning_app.meteofrance import (
    LiveFetchError,
    MeteoFranceSettings,
    fetch_live_bulletin,
)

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


XML = b'<?xml version="1.0"?><BULLETINS_NEIGE_AVALANCHE ID="15"/>'


def fetch_with(handler) -> bytes:
    settings = MeteoFranceSettings(api_key=FAKE_KEY, _env_file=None)
    return fetch_live_bulletin(settings, transport=httpx.MockTransport(handler))


def test_fetch_returns_the_bulletin_bytes() -> None:
    assert fetch_with(lambda request: httpx.Response(200, content=XML)) == XML


def test_fetch_asks_for_oisans_with_the_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=XML)

    fetch_with(handler)
    (request,) = seen
    assert (request.method, request.url.host, request.url.path) == (
        "GET", "public-api.meteofrance.fr", "/public/DPBRA/v1/massif/BRA")
    assert dict(request.url.params) == {"id-massif": "15", "format": "xml"}
    assert request.headers["apikey"] == FAKE_KEY
    assert request.extensions["timeout"]["read"] == 30


@pytest.mark.parametrize("status", [401, 403])
def test_fetch_refused_key_explained_without_showing_it(status: int) -> None:
    with pytest.raises(LiveFetchError, match="key missing, wrong or expired") as excinfo:
        fetch_with(lambda request: httpx.Response(status, text=f"Invalid key {FAKE_KEY}"))
    assert FAKE_KEY not in str(excinfo.value)


def test_fetch_no_bulletin_in_force() -> None:
    with pytest.raises(LiveFetchError, match="no Oisans bulletin currently in force"):
        fetch_with(lambda request: httpx.Response(404))


def test_fetch_other_status_named() -> None:
    with pytest.raises(LiveFetchError, match="HTTP 503"):
        fetch_with(lambda request: httpx.Response(503))


def test_fetch_timeout_passed_on() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(LiveFetchError, match="timed out after 30 s"):
        fetch_with(handler)


def test_fetch_network_error_passed_on() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LiveFetchError, match="Could not reach"):
        fetch_with(handler)


def test_settings_strip_whitespace_around_the_key() -> None:
    settings = MeteoFranceSettings(api_key=f"  {FAKE_KEY}\n", _env_file=None)
    assert settings.api_key.get_secret_value() == FAKE_KEY


def test_settings_refuse_a_blank_key() -> None:
    with pytest.raises(ValidationError):
        MeteoFranceSettings(api_key=" \n ", _env_file=None)


@pytest.mark.parametrize("bad", ["test key-not-real", "tést-key-not-real", "test-key\x00not-real"])
def test_settings_refuse_a_malformed_key_without_showing_it(bad: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        MeteoFranceSettings(api_key=bad, _env_file=None)
    assert bad not in str(excinfo.value) and "not-real" not in str(excinfo.value)


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_fetch_errors_do_not_carry_the_request(error: type[httpx.RequestError]) -> None:
    # The httpx error holds the request, and with it the key header: don't chain it.
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("failed", request=request)

    with pytest.raises(LiveFetchError) as excinfo:
        fetch_with(handler)
    assert excinfo.value.__cause__ is None and excinfo.value.__suppress_context__
