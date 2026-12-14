"""SQLite persistence and parameterized queries for monitoring evidence."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

import psycopg
from psycopg.rows import dict_row

from core.models import Detection, SecurityAlert, SecurityEvent, TelemetryPoint, VideoFrame


_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('SIMULATED', 'REAL_DETECTION')),
    status TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT,
    incomplete_notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS frames (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    frame_index INTEGER NOT NULL, timestamp TEXT NOT NULL, source TEXT,
    description TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance IN ('SIMULATED', 'REAL_DETECTION')),
    UNIQUE(session_id, frame_index)
);
CREATE TABLE IF NOT EXISTS telemetry (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    timestamp TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
    altitude REAL NOT NULL, location TEXT,
    provenance TEXT NOT NULL CHECK (provenance IN ('SIMULATED', 'REAL_DETECTION'))
);
CREATE TABLE IF NOT EXISTS frame_telemetry (
    frame_id TEXT NOT NULL REFERENCES frames(id) ON DELETE CASCADE,
    telemetry_id TEXT NOT NULL REFERENCES telemetry(id) ON DELETE CASCADE,
    PRIMARY KEY(frame_id, telemetry_id)
);
CREATE TABLE IF NOT EXISTS observations (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    frame_id TEXT NOT NULL REFERENCES frames(id) ON DELETE CASCADE,
    object_type TEXT NOT NULL, track_id TEXT NOT NULL, timestamp TEXT NOT NULL,
    confidence REAL NOT NULL, location TEXT, description TEXT NOT NULL,
    latitude REAL, longitude REAL,
    provenance TEXT NOT NULL CHECK (provenance IN ('SIMULATED', 'REAL_DETECTION'))
);
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    object_type TEXT NOT NULL, track_id TEXT, timestamp TEXT NOT NULL,
    last_seen_at TEXT NOT NULL, description TEXT NOT NULL, location TEXT,
    latitude REAL, longitude REAL, detection_count INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'CLOSED'
);
CREATE TABLE IF NOT EXISTS incident_frames (
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    frame_id TEXT NOT NULL REFERENCES frames(id) ON DELETE CASCADE,
    PRIMARY KEY(incident_id, frame_id)
);
CREATE TABLE IF NOT EXISTS incident_telemetry (
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    telemetry_id TEXT NOT NULL REFERENCES telemetry(id) ON DELETE CASCADE,
    PRIMARY KEY(incident_id, telemetry_id)
);
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    rule_id TEXT NOT NULL, severity TEXT NOT NULL, timestamp TEXT NOT NULL,
    description TEXT NOT NULL, location TEXT, acknowledged INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS alert_incidents (
    alert_id TEXT NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    PRIMARY KEY(alert_id, incident_id)
);
CREATE INDEX IF NOT EXISTS idx_frames_session_timestamp ON frames(session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_telemetry_session_timestamp ON telemetry(session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_observations_session_type_timestamp
    ON observations(session_id, object_type, timestamp);
CREATE INDEX IF NOT EXISTS idx_observations_track_frame ON observations(track_id, frame_id);
CREATE INDEX IF NOT EXISTS idx_observations_frame ON observations(frame_id);
CREATE INDEX IF NOT EXISTS idx_incidents_session_timestamp ON incidents(session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_incidents_session_type ON incidents(session_id, object_type);
CREATE INDEX IF NOT EXISTS idx_incident_frames_frame ON incident_frames(frame_id, incident_id);
CREATE INDEX IF NOT EXISTS idx_alerts_session_timestamp ON alerts(session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_session_rule_severity
    ON alerts(session_id, rule_id, severity);
CREATE INDEX IF NOT EXISTS idx_alert_incidents_incident ON alert_incidents(incident_id);
"""

_SEVERITY_ORDER = (
    "CASE severity WHEN 'CRITICAL' THEN 5 WHEN 'HIGH' THEN 4 "
    "WHEN 'MEDIUM' THEN 3 WHEN 'LOW' THEN 2 ELSE 1 END"
)


class Database:
    """Small SQL repository; each operation owns and closes its connection."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.database_url = None if path is not None else os.environ.get("DATABASE_URL")
        if self.database_url:
            self.path = self.database_url
            with self._connection() as connection:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        connection.execute(statement)
        else:
            if os.environ.get("VERCEL") == "1":
                raise DatabaseConfigurationError(
                    "DATABASE_URL must point to a persistent PostgreSQL database on Vercel"
                )
            configured_path = path or os.environ.get(
                "DRONE_SECURITY_DB",
                str(Path(__file__).resolve().parents[1] / "data" / "drone_security.sqlite3"),
            )
            self.path = str(configured_path)
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            with self._connection() as connection:
                connection.executescript(_SCHEMA)

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        if self.database_url:
            connection = psycopg.connect(
                self.database_url,
                row_factory=dict_row,
                connect_timeout=10,
                prepare_threshold=None,
            )
            try:
                yield _PostgresConnection(connection)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
            return

        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def ingest(
        self,
        *,
        session: dict[str, str],
        frames: Sequence[VideoFrame],
        telemetry: Sequence[TelemetryPoint],
        detections: Sequence[Detection],
        events: Sequence[SecurityEvent],
        alerts: Sequence[SecurityAlert],
        frame_telemetry: dict[str, TelemetryPoint],
        provenance: str,
    ) -> None:
        """Persist a complete run atomically using stable record identifiers."""
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO sessions(id, name, source_type, status, started_at, ended_at, incomplete_notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name, source_type=excluded.source_type,
                    status=excluded.status, started_at=excluded.started_at,
                    ended_at=excluded.ended_at, incomplete_notes=excluded.incomplete_notes
                """,
                tuple(session[key] for key in (
                    "id", "name", "source_type", "status",
                    "started_at", "ended_at", "incomplete_notes",
                )),
            )
            frame_indices = {frame.id: index for index, frame in enumerate(frames)}
            for frame in frames:
                connection.execute(
                    """
                    INSERT INTO frames(id, session_id, frame_index, timestamp, source, description, provenance)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        timestamp=excluded.timestamp, source=excluded.source,
                        description=excluded.description, provenance=excluded.provenance
                    """,
                    (
                        frame.id, session["id"], frame_indices[frame.id],
                        frame.timestamp.isoformat(), frame.source,
                        frame.description or "", provenance,
                    ),
                )
            for point in telemetry:
                connection.execute(
                    """
                    INSERT INTO telemetry(id, session_id, timestamp, latitude, longitude, altitude, location, provenance)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        timestamp=excluded.timestamp, latitude=excluded.latitude,
                        longitude=excluded.longitude, altitude=excluded.altitude,
                        location=excluded.location, provenance=excluded.provenance
                    """,
                    (
                        point.id, session["id"], point.timestamp.isoformat(),
                        point.latitude, point.longitude, point.altitude,
                        point.location, provenance,
                    ),
                )
            for frame_id, point in frame_telemetry.items():
                connection.execute(
                    "INSERT OR IGNORE INTO frame_telemetry(frame_id, telemetry_id) VALUES (?, ?)",
                    (frame_id, point.id),
                )
            for detection in detections:
                coordinates = detection.coordinates
                connection.execute(
                    """
                    INSERT INTO observations(
                        id, session_id, frame_id, object_type, track_id, timestamp,
                        confidence, location, description, latitude, longitude, provenance
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        frame_id=excluded.frame_id, timestamp=excluded.timestamp,
                        location=excluded.location, description=excluded.description,
                        latitude=excluded.latitude, longitude=excluded.longitude,
                        provenance=excluded.provenance
                    """,
                    (
                        detection.id, session["id"], detection.frame_id,
                        detection.object_type.value, detection.track_id or "",
                        detection.timestamp.isoformat(), detection.confidence,
                        detection.location, detection.description or "",
                        getattr(coordinates, "latitude", None),
                        getattr(coordinates, "longitude", None), provenance,
                    ),
                )
            detection_by_id = {detection.id: detection for detection in detections}
            for event in events:
                event_detections = [
                    detection_by_id[identity]
                    for identity in event.detection_ids
                    if identity in detection_by_id
                ]
                first_seen = min(
                    (item.timestamp for item in event_detections),
                    default=event.timestamp,
                )
                coordinates = event.coordinates
                connection.execute(
                    """
                    INSERT INTO incidents(
                        id, session_id, object_type, track_id, timestamp, last_seen_at,
                        description, location, latitude, longitude, detection_count, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CLOSED')
                    ON CONFLICT(id) DO UPDATE SET
                        last_seen_at=excluded.last_seen_at, description=excluded.description,
                        location=excluded.location, latitude=excluded.latitude,
                        longitude=excluded.longitude, detection_count=excluded.detection_count
                    """,
                    (
                        event.id, session["id"], event.object_type.value, event.track_id,
                        first_seen.isoformat(), event.timestamp.isoformat(),
                        event.description, event.location,
                        coordinates.latitude if coordinates else None,
                        coordinates.longitude if coordinates else None,
                        event.detection_count,
                    ),
                )
                for frame_id in event.related_frame_ids:
                    connection.execute(
                        "INSERT OR IGNORE INTO incident_frames(incident_id, frame_id) VALUES (?, ?)",
                        (event.id, frame_id),
                    )
                    point = frame_telemetry.get(frame_id)
                    if point is not None:
                        connection.execute(
                            "INSERT OR IGNORE INTO incident_telemetry(incident_id, telemetry_id) VALUES (?, ?)",
                            (event.id, point.id),
                        )
            known_incidents = {event.id for event in events}
            for alert in alerts:
                if alert.rule_id is None:
                    raise ValueError(f"Alert {alert.id} has no triggering rule_id")
                stable_alert_id = _stable_id(
                    session["id"], alert.rule_id,
                    ",".join(sorted(alert.event_ids)), alert.location or "",
                )
                connection.execute(
                    """
                    INSERT INTO alerts(id, session_id, rule_id, severity, timestamp, description, location, acknowledged)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        severity=excluded.severity, timestamp=excluded.timestamp,
                        description=excluded.description, location=excluded.location
                    """,
                    (
                        stable_alert_id, session["id"], alert.rule_id,
                        alert.severity.value, alert.timestamp.isoformat(),
                        alert.description, alert.location, int(alert.acknowledged),
                    ),
                )
                for incident_id in alert.event_ids:
                    if incident_id in known_incidents:
                        connection.execute(
                            "INSERT OR IGNORE INTO alert_incidents(alert_id, incident_id) VALUES (?, ?)",
                            (stable_alert_id, incident_id),
                        )

    def get_session(self, session_id: str) -> dict | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_overview(self, session_id: str) -> dict[str, int]:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM frames WHERE session_id = ?) AS frames,
                    (SELECT COUNT(*) FROM observations WHERE session_id = ?) AS observations,
                    (SELECT COUNT(*) FROM incidents WHERE session_id = ?) AS incidents,
                    (SELECT COUNT(*) FROM incidents WHERE session_id = ? AND status = 'OPEN') AS active_incidents,
                    (SELECT COUNT(*) FROM alerts WHERE session_id = ?) AS alerts,
                    (SELECT COUNT(DISTINCT a.id)
                       FROM alerts a JOIN alert_incidents ai ON ai.alert_id = a.id
                       JOIN incidents i ON i.id = ai.incident_id
                      WHERE a.session_id = ? AND a.rule_id = 'restricted_area_intrusion'
                        AND i.object_type = 'vehicle') AS vehicle_entries,
                    (SELECT COUNT(*) FROM frames f WHERE f.session_id = ? AND NOT EXISTS
                       (SELECT 1 FROM frame_telemetry ft WHERE ft.frame_id = f.id))
                       AS frames_without_telemetry
                """,
                (session_id,) * 7,
            ).fetchone()
            return dict(row)

    def list_incidents(self, session_id: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                f"""
                SELECT i.*,
                    (SELECT a.severity FROM alerts a JOIN alert_incidents ai ON ai.alert_id=a.id
                     WHERE ai.incident_id=i.id ORDER BY {_SEVERITY_ORDER} DESC LIMIT 1) AS severity,
                    (SELECT a.location FROM alerts a JOIN alert_incidents ai ON ai.alert_id=a.id
                     WHERE ai.incident_id=i.id ORDER BY a.timestamp LIMIT 1) AS triggering_location,
                    (SELECT group_concat(a.rule_id, ', ')
                     FROM alerts a JOIN alert_incidents ai ON ai.alert_id=a.id
                     WHERE ai.incident_id=i.id) AS rule_ids,
                    (SELECT group_concat(frame_id, ', ')
                     FROM incident_frames WHERE incident_id=i.id) AS evidence_frame_ids
                FROM incidents i WHERE i.session_id = ? ORDER BY i.timestamp, i.id
                """,
                (session_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_alerts(self, session_id: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT a.*,
                    (SELECT group_concat(incident_id, ', ')
                     FROM alert_incidents WHERE alert_id=a.id) AS incident_ids,
                    (SELECT group_concat(DISTINCT f.id)
                     FROM alert_incidents ai JOIN incident_frames inf ON inf.incident_id=ai.incident_id
                     JOIN frames f ON f.id=inf.frame_id WHERE ai.alert_id=a.id) AS evidence_frame_ids
                FROM alerts a WHERE a.session_id = ? ORDER BY a.timestamp, a.id
                """,
                (session_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def acknowledge_alert(self, alert_id: str) -> None:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE alerts SET acknowledged=1 WHERE id=?",
                (alert_id,),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Unknown alert ID: {alert_id!r}")

    def get_incident_details(self, incident_id: str) -> dict | None:
        with self._connection() as connection:
            incident = connection.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if not incident:
                return None
            frames = connection.execute(
                """
                SELECT f.*, group_concat(DISTINCT o.provenance) AS observation_provenance
                FROM incident_frames inf JOIN frames f ON f.id=inf.frame_id
                LEFT JOIN observations o ON o.frame_id=f.id
                WHERE inf.incident_id = ? GROUP BY f.id ORDER BY f.timestamp
                """,
                (incident_id,),
            ).fetchall()
            telemetry = connection.execute(
                """
                SELECT t.* FROM incident_telemetry it JOIN telemetry t ON t.id=it.telemetry_id
                WHERE it.incident_id = ? ORDER BY t.timestamp
                """,
                (incident_id,),
            ).fetchall()
            alerts = connection.execute(
                """
                SELECT a.* FROM alert_incidents ai JOIN alerts a ON a.id=ai.alert_id
                WHERE ai.incident_id = ? ORDER BY a.timestamp
                """,
                (incident_id,),
            ).fetchall()
            incident_record = dict(incident)
            incident_record["triggering_location"] = next(
                (row["location"] for row in alerts if row["location"]),
                incident_record["location"],
            )
            return {
                "incident": incident_record,
                "frames": [dict(row) for row in frames],
                "telemetry": [dict(row) for row in telemetry],
                "alerts": [dict(row) for row in alerts],
            }

    def search_frames(self, session_id: str, query: str = "") -> list[dict]:
        search = f"%{query.strip()}%"
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT f.*,
                    (SELECT group_concat(DISTINCT o.object_type)
                     FROM observations o WHERE o.frame_id=f.id) AS object_types,
                    (SELECT group_concat(DISTINCT o.provenance)
                     FROM observations o WHERE o.frame_id=f.id) AS observation_provenance,
                    (SELECT group_concat(DISTINCT i.id)
                     FROM incident_frames inf JOIN incidents i ON i.id=inf.incident_id
                     WHERE inf.frame_id=f.id) AS incident_ids,
                    (SELECT group_concat(t.location || ' @ ' ||
                                         CAST(ROUND(CAST(t.altitude AS NUMERIC), 1) AS TEXT) || 'm')
                     FROM frame_telemetry ft JOIN telemetry t ON t.id=ft.telemetry_id
                     WHERE ft.frame_id=f.id) AS telemetry_context
                FROM frames f WHERE f.session_id = ?
                  AND (? = '%%' OR f.id LIKE ? OR f.timestamp LIKE ?
                       OR f.description LIKE ?
                       OR EXISTS (SELECT 1 FROM observations o
                                  WHERE o.frame_id=f.id AND o.object_type LIKE ?)
                       OR EXISTS (SELECT 1 FROM incident_frames inf
                                  WHERE inf.frame_id=f.id AND inf.incident_id LIKE ?))
                ORDER BY f.timestamp, f.frame_index
                """,
                (session_id, search, search, search, search, search, search),
            ).fetchall()
            return [dict(row) for row in rows]

    def vehicle_intrusions(self, session_id: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT a.id AS alert_id, a.timestamp, a.severity, a.rule_id,
                       a.description, a.location, i.id AS incident_id,
                       i.object_type, i.track_id,
                       (SELECT group_concat(frame_id, ', ')
                        FROM incident_frames WHERE incident_id=i.id) AS evidence_frame_ids
                FROM alerts a JOIN alert_incidents ai ON ai.alert_id=a.id
                JOIN incidents i ON i.id=ai.incident_id
                WHERE a.session_id=? AND a.rule_id='restricted_area_intrusion'
                  AND i.object_type='vehicle'
                ORDER BY a.timestamp, a.id
                """,
                (session_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def vehicle_tracks(self, session_id: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT o.track_id, MIN(o.timestamp) AS first_seen, MAX(o.timestamp) AS last_seen,
                       group_concat(DISTINCT o.id) AS observation_ids,
                       group_concat(DISTINCT o.frame_id) AS evidence_frame_ids,
                       (SELECT group_concat(DISTINCT i.id) FROM incidents i
                        WHERE i.session_id=o.session_id AND i.track_id=o.track_id) AS incident_ids
                FROM observations o WHERE o.session_id=? AND o.object_type='vehicle'
                GROUP BY o.track_id ORDER BY first_seen
                """,
                (session_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def gate_activity(self, session_id: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT i.id, i.object_type, i.timestamp,
                       COALESCE((SELECT a.location FROM alerts a
                                 JOIN alert_incidents ai ON ai.alert_id=a.id
                                 WHERE ai.incident_id=i.id ORDER BY a.timestamp LIMIT 1),
                                i.location) AS location,
                       i.description,
                       (SELECT group_concat(frame_id, ', ')
                        FROM incident_frames WHERE incident_id=i.id) AS evidence_frame_ids
                FROM incidents i WHERE i.session_id=? AND (
                    lower(COALESCE(i.location, '')) LIKE '%gate%'
                    OR EXISTS (
                        SELECT 1 FROM incident_frames inf
                        JOIN observations o ON o.frame_id=inf.frame_id
                        WHERE inf.incident_id=i.id
                          AND lower(COALESCE(o.location, '')) LIKE '%gate%'
                    )
                ) ORDER BY i.timestamp
                """,
                (session_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def events_between(self, session_id: str, start: str, end: str) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT i.id, i.object_type, i.timestamp, i.last_seen_at, i.location,
                       i.description, (SELECT group_concat(frame_id, ', ')
                                       FROM incident_frames WHERE incident_id=i.id) AS evidence_frame_ids
                FROM incidents i WHERE i.session_id=? AND i.timestamp >= ? AND i.timestamp <= ?
                ORDER BY i.timestamp, i.id
                """,
                (session_id, start, end),
            ).fetchall()
            return [dict(row) for row in rows]

    def highest_severity(self, session_id: str) -> dict | None:
        with self._connection() as connection:
            row = connection.execute(
                f"""
                SELECT i.id AS incident_id, i.object_type, i.timestamp,
                       COALESCE(a.location, i.location) AS location,
                       a.severity, a.rule_id, a.description AS alert_description,
                       (SELECT group_concat(frame_id, ', ')
                        FROM incident_frames WHERE incident_id=i.id) AS evidence_frame_ids
                FROM incidents i JOIN alert_incidents ai ON ai.incident_id=i.id
                JOIN alerts a ON a.id=ai.alert_id WHERE i.session_id=?
                ORDER BY {_SEVERITY_ORDER} DESC, a.timestamp LIMIT 1
                """,
                (session_id,),
            ).fetchone()
            return dict(row) if row else None

    def summary_records(self, session_id: str) -> dict:
        with self._connection() as connection:
            severity_rows = connection.execute(
                "SELECT severity, COUNT(*) AS count FROM alerts WHERE session_id=? GROUP BY severity",
                (session_id,),
            ).fetchall()
            missing = connection.execute(
                """
                SELECT COUNT(*) AS count FROM frames f WHERE f.session_id=?
                  AND NOT EXISTS (SELECT 1 FROM frame_telemetry ft WHERE ft.frame_id=f.id)
                """,
                (session_id,),
            ).fetchone()
            return {
                "severity_counts": {row["severity"]: row["count"] for row in severity_rows},
                "frames_without_telemetry": missing["count"],
            }


def _stable_id(*parts: str) -> str:
    payload = "\x1f".join(parts).encode("utf-8")
    return f"alert-{hashlib.sha256(payload).hexdigest()[:24]}"


class DatabaseConfigurationError(RuntimeError):
    """Raised when a deployment has no configured persistent database."""


class _PostgresConnection:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return self._connection.execute(_translate_postgres_sql(sql), params)


def _translate_postgres_sql(sql: str) -> str:
    """Translate the small set of SQLite SQL idioms used by this repository."""
    sql = _translate_group_concat(sql)
    if re.match(r"\s*INSERT\s+OR\s+IGNORE\s+INTO\b", sql, re.IGNORECASE):
        sql = re.sub(
            r"INSERT\s+OR\s+IGNORE\s+INTO\b",
            "INSERT INTO",
            sql,
            count=1,
            flags=re.IGNORECASE,
        ).rstrip().rstrip(";")
        sql += " ON CONFLICT DO NOTHING"
    return sql.replace("?", "%s")


def _translate_group_concat(sql: str) -> str:
    """Map SQLite group_concat calls to PostgreSQL string_agg calls."""
    pattern = re.compile(r"\bgroup_concat\s*\(", re.IGNORECASE)
    while True:
        match = pattern.search(sql)
        if match is None:
            return sql
        opening = match.end() - 1
        depth = 1
        quote: str | None = None
        closing = opening + 1
        while closing < len(sql) and depth:
            character = sql[closing]
            if quote:
                if character == quote:
                    if closing + 1 < len(sql) and sql[closing + 1] == quote:
                        closing += 1
                    else:
                        quote = None
            elif character in ("'", '"'):
                quote = character
            elif character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
            closing += 1
        if depth:
            raise ValueError("Unclosed group_concat expression")

        arguments = sql[opening + 1 : closing - 1]
        argument_depth = 0
        quote = None
        separator_index = None
        for index, character in enumerate(arguments):
            if quote:
                if character == quote:
                    if index + 1 < len(arguments) and arguments[index + 1] == quote:
                        continue
                    quote = None
            elif character in ("'", '"'):
                quote = character
            elif character == "(":
                argument_depth += 1
            elif character == ")":
                argument_depth -= 1
            elif character == "," and argument_depth == 0:
                separator_index = index
                break

        if separator_index is None:
            expression = arguments.strip()
            separator = "','"
        else:
            expression = arguments[:separator_index].strip()
            separator = arguments[separator_index + 1 :].strip()
        distinct = ""
        if expression[:9].upper() == "DISTINCT ":
            distinct = "DISTINCT "
            expression = expression[9:].strip()
        replacement = f"string_agg({distinct}{expression}, {separator})"
        sql = sql[: match.start()] + replacement + sql[closing:]