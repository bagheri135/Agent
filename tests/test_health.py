from fastapi.testclient import TestClient

from agent import __version__
from agent.main import create_app


def test_health_check_returns_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Agent",
        "version": __version__,
    }
