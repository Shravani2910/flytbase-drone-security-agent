"""Endpoint tests for the FastAPI simulated demo."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import API_PREFIX, create_app
from api.main import configured_cors_origins
from data.demo_scenario import SESSION_ID
from database.db import (
    Database,
    DatabaseConfigurationError,
    _translate_postgres_sql,
)


@pytest.fixture
def client(tmp_path: Path):
    database = Database(tmp_path / "api.sqlite3")
    with TestClient(create_app(database)) as test_client:
        yield test_client, database


def _run_demo(client: TestClient) -> dict:
    response = client.post(f"{API_PREFIX}/demo/run")
    assert response.status_code == 200
    return response.json()


def test_health_checks(client):
    test_client, _ = client
    assert test_client.get(f"{API_PREFIX}/health/live").json() == {"status": "ok"}
    assert test_client.get(f"{API_PREFIX}/health/ready").json() == {"status": "ready"}


def test_demo_session_and_session_overview_keep_simulated_provenance(client):
    test_client, _ = client

    demo = _run_demo(test_client)
    assert demo["source_type"] == "SIMULATED"
    assert demo["session"]["source_type"] == "SIMULATED"
    assert all(frame["provenance"] == "SIMULATED" for frame in demo["frames"])
    assert len(demo["incidents"]) == 3

    session_response = test_client.get(f"{API_PREFIX}/sessions/{SESSION_ID}")
    assert session_response.status_code == 200
    assert session_response.json()["source_type"] == "SIMULATED"
    overview = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/overview"
    )
    assert overview.status_code == 200
    assert overview.json()["source_type"] == "SIMULATED"
    assert overview.json()["overview"]["vehicle_entries"] == 2


def test_incident_timeline_filters_and_details(client):
    test_client, _ = client
    demo = _run_demo(test_client)

    filtered = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/incidents",
        params={"object_type": "vehicle", "severity": "HIGH", "limit": 1},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 2
    assert len(filtered.json()["items"]) == 1
    incident_id = demo["incidents"][0]["id"]

    details = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/incidents/{incident_id}"
    )
    assert details.status_code == 200
    assert details.json()["source_type"] == "SIMULATED"
    assert details.json()["detail"]["incident"]["id"] == incident_id

    invalid_range = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/incidents",
        params={
            "start": "2026-12-13T10:05:00Z",
            "end": "2026-12-13T10:00:00Z",
        },
    )
    assert invalid_range.status_code == 422


def test_evidence_search_filters_and_pagination(client):
    test_client, _ = client
    _run_demo(test_client)

    response = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/frames",
        params={
            "q": "vehicle",
            "provenance": "SIMULATED",
            "object_type": "vehicle",
            "limit": 2,
        },
    )
    assert response.status_code == 200
    assert response.json()["total"] == 6
    assert len(response.json()["items"]) == 2
    assert all(item["provenance"] == "SIMULATED" for item in response.json()["items"])

    invalid_filter = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/frames",
        params={"provenance": "UNKNOWN"},
    )
    assert invalid_filter.status_code == 422


def test_alert_filters_acknowledgement_and_persistence(client):
    test_client, database = client
    demo = _run_demo(test_client)
    alert_id = demo["alerts"][0]["id"]

    filtered = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/alerts",
        params={"severity": "HIGH", "acknowledged": "false"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 2
    assert filtered.json()["source_type"] == "SIMULATED"

    acknowledged = test_client.post(
        f"{API_PREFIX}/sessions/{SESSION_ID}/alerts/{alert_id}/acknowledge"
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()["source_type"] == "SIMULATED"
    assert acknowledged.json()["alert"]["acknowledged"] is True
    assert database.list_alerts(SESSION_ID)[0]["acknowledged"] == 1


def test_analyst_supported_and_unsupported_queries(client):
    test_client, _ = client
    _run_demo(test_client)

    supported = test_client.post(
        f"{API_PREFIX}/sessions/{SESSION_ID}/analyst/query",
        json={"question": "How many vehicle intrusion incidents occurred?"},
    )
    assert supported.status_code == 200
    assert supported.json()["source_type"] == "SIMULATED"
    assert supported.json()["supported"] is True
    assert len(supported.json()["records"]) == 2

    unsupported = test_client.post(
        f"{API_PREFIX}/sessions/{SESSION_ID}/analyst/query",
        json={"question": "Will there be an intrusion tomorrow?"},
    )
    assert unsupported.status_code == 200
    assert unsupported.json()["supported"] is False
    assert unsupported.json()["records"] == []

    invalid_question = test_client.post(
        f"{API_PREFIX}/sessions/{SESSION_ID}/analyst/query",
        json={"question": "  "},
    )
    assert invalid_question.status_code == 422


def test_session_report(client):
    test_client, _ = client
    _run_demo(test_client)

    response = test_client.get(f"{API_PREFIX}/sessions/{SESSION_ID}/report")
    assert response.status_code == 200
    assert response.json()["source_type"] == "SIMULATED"
    assert response.json()["frames_processed"] == 9
    assert response.json()["vehicle_intrusions"] == 2


@pytest.mark.parametrize(
    "path",
    [
        "/sessions/unknown-session",
        "/sessions/unknown-session/overview",
        "/sessions/unknown-session/incidents",
        "/sessions/unknown-session/incidents/unknown-incident",
        "/sessions/unknown-session/frames",
        "/sessions/unknown-session/alerts",
        "/sessions/unknown-session/report",
    ],
)
def test_unknown_session_ids_return_404(client, path):
    test_client, _ = client
    response = test_client.get(f"{API_PREFIX}{path}")
    assert response.status_code == 404


def test_unknown_incident_and_alert_ids_return_404(client):
    test_client, _ = client
    _run_demo(test_client)

    incident = test_client.get(
        f"{API_PREFIX}/sessions/{SESSION_ID}/incidents/unknown-incident"
    )
    alert = test_client.post(
        f"{API_PREFIX}/sessions/{SESSION_ID}/alerts/unknown-alert/acknowledge"
    )
    assert incident.status_code == 404
    assert alert.status_code == 404


def test_unknown_session_analyst_query_returns_404(client):
    test_client, _ = client
    response = test_client.post(
        f"{API_PREFIX}/sessions/unknown-session/analyst/query",
        json={"question": "Which vehicles were observed?"},
    )
    assert response.status_code == 404


def test_cors_is_limited_to_explicit_configured_origins(client):
    test_client, _ = client
    allowed = test_client.options(
        f"{API_PREFIX}/health/live",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    disallowed = test_client.options(
        f"{API_PREFIX}/health/live",
        headers={
            "Origin": "https://not-configured.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in disallowed.headers


def test_cors_requires_explicit_non_wildcard_origins(monkeypatch):
    monkeypatch.setenv(
        "DRONE_SECURITY_CORS_ORIGINS",
        "https://frontend.example, https://preview.example",
    )
    assert configured_cors_origins() == [
        "https://frontend.example",
        "https://preview.example",
    ]

    monkeypatch.setenv("DRONE_SECURITY_CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="non-wildcard"):
        configured_cors_origins()


def test_postgres_sql_translation_preserves_distinct_and_separators():
    sql = """
        SELECT group_concat(DISTINCT f.id),
               group_concat(a.rule_id, ', ')
        FROM frames f JOIN alerts a ON a.session_id = ?
        WHERE f.id = ?
    """
    translated = _translate_postgres_sql(sql)
    assert "string_agg(DISTINCT f.id, ',')" in translated
    assert "string_agg(a.rule_id, ', ')" in translated
    assert "a.session_id = %s" in translated
    assert "f.id = %s" in translated


def test_postgres_sql_translation_supports_insert_ignore():
    translated = _translate_postgres_sql(
        "INSERT OR IGNORE INTO frames(id) VALUES (?)"
    )
    assert translated == (
        "INSERT INTO frames(id) VALUES (%s) ON CONFLICT DO NOTHING"
    )


def test_vercel_requires_persistent_database(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(DatabaseConfigurationError, match="DATABASE_URL"):
        Database()
