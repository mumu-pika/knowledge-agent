from fastapi.testclient import TestClient

from app.db.session import session_factory
from app.main import app


def test_liveness_is_available_without_model_or_database() -> None:
    response = TestClient(app).get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_reports_missing_database(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    session_factory.cache_clear()
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503
