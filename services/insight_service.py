"""Explicit deterministic question intents and database-backed summaries."""

from __future__ import annotations

import re

from core.models import parse_timestamp
from database.db import Database


_BETWEEN = re.compile(
    r"show\s+(?:me\s+)?events?\s+between\s+"
    r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)"
    r"\s+and\s+"
    r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)",
    re.IGNORECASE,
)


class InsightService:
    """Serve only supported intents whose answers come from persisted records."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def answer(self, session_id: str, question: str) -> dict:
        if not isinstance(question, str) or not question.strip():
            return self._unsupported()
        original = question.strip()
        normalized = original.lower()

        between = _BETWEEN.fullmatch(original.rstrip("?.!"))
        if between:
            try:
                start = parse_timestamp(between.group(1)).isoformat()
                end = parse_timestamp(between.group(2)).isoformat()
            except ValueError:
                return {
                    "supported": False,
                    "intent": "events_between",
                    "answer": "Use two valid ISO-8601 timestamps for the requested interval.",
                    "records": [],
                }
            if start > end:
                return {
                    "supported": False,
                    "intent": "events_between",
                    "answer": "The start timestamp must be earlier than or equal to the end timestamp.",
                    "records": [],
                }
            records = self.database.events_between(session_id, start, end)
            return self._result(
                "events_between",
                f"Found {len(records)} event(s) in the requested interval.",
                records,
            )

        if (
            ("how many" in normalized or "count" in normalized)
            and "vehicle" in normalized
            and any(word in normalized for word in ("enter", "entered", "entry", "intrusion"))
        ):
            records = self.database.vehicle_intrusions(session_id)
            return self._result(
                "vehicle_intrusion_count",
                f"{len(records)} distinct vehicle intrusion incident(s) are recorded.",
                records,
            )

        if "which vehicles" in normalized or "vehicles observed" in normalized:
            records = self.database.vehicle_tracks(session_id)
            return self._result(
                "vehicle_tracks",
                f"Found {len(records)} distinct vehicle track(s) in the observations.",
                records,
            )

        if "main gate" in normalized or "near the gate" in normalized:
            records = self.database.gate_activity(session_id)
            return self._result(
                "gate_activity",
                f"Found {len(records)} incident(s) with stored evidence associated with the main gate.",
                records,
            )

        if "security alert" in normalized or "security alerts" in normalized:
            records = self.database.list_alerts(session_id)
            return self._result(
                "security_alerts",
                f"{len(records)} security alert(s) are recorded.",
                records,
            )

        if "highest severity" in normalized or "most severe" in normalized:
            record = self.database.highest_severity(session_id)
            records = [record] if record else []
            answer = (
                f"Highest recorded severity is {record['severity']} "
                f"for incident {record['incident_id']}."
                if record else "No security-alert incidents are recorded."
            )
            return self._result("highest_severity", answer, records)

        return self._unsupported()

    def session_summary(self, session_id: str) -> dict:
        session = self.database.get_session(session_id)
        if session is None:
            raise KeyError(f"Unknown monitoring session: {session_id!r}")
        overview = self.database.get_overview(session_id)
        incidents = self.database.list_incidents(session_id)
        alerts = self.database.list_alerts(session_id)
        stored = self.database.summary_records(session_id)
        entry_records = self.database.vehicle_intrusions(session_id)
        severity_order = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")
        severity_counts = {
            severity: stored["severity_counts"].get(severity, 0)
            for severity in severity_order
        }
        timeline = [
            {
                "incident_id": incident["id"],
                "timestamp": incident["timestamp"],
                "object_type": incident["object_type"],
                "location": incident["triggering_location"] or incident["location"],
                "severity": incident["severity"],
                "evidence_frame_ids": incident["evidence_frame_ids"] or "",
            }
            for incident in incidents
        ]
        missing = []
        if session["status"] != "COMPLETE":
            missing.append(f"Processing status: {session['status']}.")
        if stored["frames_without_telemetry"]:
            missing.append(
                f"{stored['frames_without_telemetry']} frame(s) lack associated telemetry."
            )
        if session["incomplete_notes"]:
            missing.append(session["incomplete_notes"])
        if not missing:
            missing.append("No incomplete processing or missing telemetry is recorded.")
        return {
            "session_id": session_id,
            "source_type": session["source_type"],
            "frames_processed": overview["frames"],
            "object_observations": overview["observations"],
            "distinct_incidents": overview["incidents"],
            "vehicle_intrusions": len(entry_records),
            "alerts_by_severity": severity_counts,
            "important_events": timeline,
            "missing_data": missing,
            "alerts": alerts,
        }

    @staticmethod
    def _result(intent: str, answer: str, records: list[dict]) -> dict:
        return {"supported": True, "intent": intent, "answer": answer, "records": records}

    @staticmethod
    def _unsupported() -> dict:
        return {
            "supported": False,
            "intent": None,
            "answer": (
                "I can answer stored-record questions about vehicle entries, observed "
                "vehicle tracks, main-gate activity, security alerts, events between "
                "ISO timestamps, and highest severity. Unsupported questions are not guessed."
            ),
            "records": [],
        }
