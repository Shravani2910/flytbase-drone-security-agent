"""Persistence and end-to-end coverage for the analyst demo services."""

import sqlite3
from pathlib import Path

from database.db import Database
from data.demo_scenario import SESSION_ID
from services.insight_service import InsightService
from services.monitoring_service import MonitoringService
from streamlit.testing.v1 import AppTest


def build_services(path):
    database = Database(path)
    return database, MonitoringService(database), InsightService(database)


def test_full_scenario_uses_existing_rules_and_links_incident_evidence(tmp_path):
    database, monitoring, _ = build_services(tmp_path / "monitoring.sqlite3")

    result = monitoring.run_demo_session()

    assert result["overview"]["frames"] == 9
    assert result["overview"]["observations"] == 9
    assert result["overview"]["incidents"] == 3
    assert result["overview"]["vehicle_entries"] == 2
    assert result["overview"]["frames_without_telemetry"] == 0
    assert {alert["rule_id"] for alert in result["alerts"]} == {
        "restricted_area_intrusion",
        "person_loitering",
    }

    vehicle_incidents = [
        incident for incident in result["incidents"]
        if incident["object_type"] == "vehicle"
    ]
    assert len(vehicle_incidents) == 2
    for incident in vehicle_incidents:
        detail = database.get_incident_details(incident["id"])
        assert detail is not None
        assert detail["incident"]["triggering_location"] == "Restricted Main Gate"
        assert len(detail["frames"]) == 3
        assert len(detail["telemetry"]) == 3
        assert detail["alerts"][0]["rule_id"] == "restricted_area_intrusion"


def test_observation_provenance_is_explicit_and_never_promoted_to_real(tmp_path):
    path = tmp_path / "provenance.sqlite3"
    database, monitoring, _ = build_services(path)
    monitoring.run_demo_session()

    with sqlite3.connect(path) as connection:
        observation_provenance = connection.execute(
            "SELECT DISTINCT provenance FROM observations"
        ).fetchall()
        frame_provenance = connection.execute(
            "SELECT DISTINCT provenance FROM frames"
        ).fetchall()
    assert observation_provenance == [("SIMULATED",)]
    assert frame_provenance == [("SIMULATED",)]
    assert database.get_session(SESSION_ID)["source_type"] == "SIMULATED"


def test_demo_ingestion_is_idempotent_and_survives_database_reopen(tmp_path):
    path = tmp_path / "persistent.sqlite3"
    _, first_monitoring, _ = build_services(path)
    initial = first_monitoring.run_demo_session()
    initial_ids = {row["id"] for row in initial["incidents"]}
    initial_alert_ids = {row["id"] for row in initial["alerts"]}

    reopened_db, reopened_monitoring, _ = build_services(path)
    replayed = reopened_monitoring.run_demo_session()

    assert replayed["overview"] == initial["overview"]
    assert {row["id"] for row in replayed["incidents"]} == initial_ids
    assert {row["id"] for row in replayed["alerts"]} == initial_alert_ids
    assert len(reopened_db.search_frames(SESSION_ID)) == 9


def test_question_intents_are_deterministic_and_return_evidence_references(tmp_path):
    _, monitoring, analyst = build_services(tmp_path / "questions.sqlite3")
    monitoring.run_demo_session()

    count = analyst.answer(SESSION_ID, "How many distinct vehicle intrusion incidents occurred?")
    assert count["intent"] == "vehicle_intrusion_count"
    assert count["answer"].startswith("2 distinct")
    assert len(count["records"]) == 2
    assert all(record["incident_id"] and record["evidence_frame_ids"] for record in count["records"])
    entries = analyst.answer(SESSION_ID, "How many times did a vehicle enter?")
    assert entries["intent"] == "vehicle_intrusion_count"
    assert len(entries["records"]) == 2

    tracks = analyst.answer(SESSION_ID, "Which vehicles were observed?")
    assert tracks["intent"] == "vehicle_tracks"
    assert tracks["records"][0]["track_id"] == "vehicle-demo-01"
    assert tracks["records"][0]["incident_ids"]
    assert tracks["records"][0]["evidence_frame_ids"]

    gate = analyst.answer(SESSION_ID, "What happened near the main gate?")
    assert gate["intent"] == "gate_activity"
    assert len(gate["records"]) == 3
    assert all(record["id"] and record["evidence_frame_ids"] for record in gate["records"])

    alerts = analyst.answer(SESSION_ID, "Which security alerts were generated?")
    assert alerts["intent"] == "security_alerts"
    assert len(alerts["records"]) == 3
    assert all(record["rule_id"] and record["incident_ids"] for record in alerts["records"])

    highest = analyst.answer(SESSION_ID, "What was the highest severity incident?")
    assert highest["intent"] == "highest_severity"
    assert highest["records"][0]["severity"] == "HIGH"
    assert highest["records"][0]["incident_id"]


def test_time_range_question_validates_inputs_and_returns_linked_events(tmp_path):
    _, monitoring, analyst = build_services(tmp_path / "time-range.sqlite3")
    monitoring.run_demo_session()

    response = analyst.answer(
        SESSION_ID,
        "Show events between 2026-12-13T10:00:00Z and 2026-12-13T10:02:00Z?",
    )
    assert response["intent"] == "events_between"
    assert len(response["records"]) == 2
    assert all(record["evidence_frame_ids"] for record in response["records"])

    invalid = analyst.answer(
        SESSION_ID,
        "Show events between 2026-99-99T10:00:00Z and 2026-12-13T10:02:00Z",
    )
    assert not invalid["supported"]
    assert "valid ISO-8601" in invalid["answer"]

    reversed_range = analyst.answer(
        SESSION_ID,
        "Show events between 2026-12-13T10:02:00Z and 2026-12-13T10:00:00Z",
    )
    assert not reversed_range["supported"]
    assert "earlier" in reversed_range["answer"]


def test_unsupported_question_does_not_make_up_an_answer(tmp_path):
    _, monitoring, analyst = build_services(tmp_path / "unsupported.sqlite3")
    monitoring.run_demo_session()

    response = analyst.answer(SESSION_ID, "Will there be an intrusion tomorrow?")

    assert not response["supported"]
    assert response["records"] == []
    assert "not guessed" in response["answer"]


def test_summary_is_reproducible_and_reports_counts_and_missing_data(tmp_path):
    _, monitoring, analyst = build_services(tmp_path / "summary.sqlite3")
    monitoring.run_demo_session()

    first = analyst.session_summary(SESSION_ID)
    second = analyst.session_summary(SESSION_ID)

    assert first == second
    assert first["source_type"] == "SIMULATED"
    assert first["frames_processed"] == 9
    assert first["object_observations"] == 9
    assert first["distinct_incidents"] == 3
    assert first["vehicle_intrusions"] == 2
    assert first["alerts_by_severity"] == {
        "CRITICAL": 0, "HIGH": 2, "MEDIUM": 1, "LOW": 0, "INFO": 0,
    }
    assert len(first["important_events"]) == 3
    assert "No incomplete processing" in first["missing_data"][0]


def test_frame_search_is_parameterized_and_can_find_incident_evidence(tmp_path):
    database, monitoring, _ = build_services(tmp_path / "search.sqlite3")
    monitoring.run_demo_session()

    assert len(database.search_frames(SESSION_ID, "vehicle")) == 6
    assert database.search_frames(SESSION_ID, "' OR 1=1 --") == []


def test_alert_acknowledgement_persists(tmp_path):
    database, monitoring, _ = build_services(tmp_path / "acknowledgement.sqlite3")
    result = monitoring.run_demo_session()
    alert_id = result["alerts"][0]["id"]

    database.acknowledge_alert(alert_id)

    reopened = Database(tmp_path / "acknowledgement.sqlite3")
    alert = next(item for item in reopened.list_alerts(SESSION_ID) if item["id"] == alert_id)
    assert alert["acknowledged"] == 1


def test_dashboard_sections_render_and_alert_acknowledgement_works(tmp_path, monkeypatch):
    database_path = tmp_path / "dashboard.sqlite3"
    monkeypatch.setenv("DRONE_SECURITY_DB", str(database_path))
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=20).run()

    for section in (
        "Overview",
        "Incident timeline",
        "Evidence explorer",
        "Incident detail",
        "Security alerts",
        "Analyst",
        "Session report",
    ):
        app.session_state["dashboard_section"] = section
        app.run()
        assert not app.exception, f"{section}: {[item.message for item in app.exception]}"

    app.session_state["dashboard_section"] = "Security alerts"
    app.run()
    next(button for button in app.button if button.label == "Acknowledge").click().run()

    assert not app.exception
    assert any(alert["acknowledged"] for alert in Database(database_path).list_alerts(SESSION_ID))
