import pytest
from fastapi.testclient import TestClient

from ski_avalanche_warning_app.main import app
from ski_avalanche_warning_app.models import DISCLAIMER

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ask_returns_answer_with_citation_and_disclaimer() -> None:
    response = client.post(
        "/ask", json={"question": "Is it safe to ski off-piste tomorrow?"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"]
    assert len(body["citations"]) >= 1
    assert body["citations"][0]["url"].startswith("https://")
    assert body["disclaimer"] == DISCLAIMER
    assert body["summary"] is None


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_ask_rejects_invalid_question(question: str) -> None:
    response = client.post("/ask", json={"question": question})

    assert response.status_code == 422


def test_ask_rejects_missing_question() -> None:
    response = client.post("/ask", json={})

    assert response.status_code == 422
