"""Structured alert creation, incident correlation, and acknowledgement."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from math import isfinite

from .models import SecurityAlert, Severity, parse_timestamp


_SEVERITY_RANK = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


def _normalize_severity(value: Severity | str) -> Severity:
    if isinstance(value, Severity):
        return value
    try:
        return Severity(str(value).upper())
    except ValueError as exc:
        raise ValueError(
            "Severity must be INFO, LOW, MEDIUM, HIGH or CRITICAL"
        ) from exc


class AlertEngine:
    """Create and retain alerts, suppressing repeated incident notifications."""

    def __init__(self, correlation_window_seconds: float = 60.0) -> None:
        if (
            not isfinite(correlation_window_seconds)
            or correlation_window_seconds < 0
        ):
            raise ValueError("correlation_window_seconds must be finite and non-negative")
        self.correlation_window = timedelta(seconds=correlation_window_seconds)
        self.alerts: list[SecurityAlert] = []
        self._incident_alerts: dict[str, SecurityAlert] = {}
        self._correlation_keys: dict[str, str] = {}
        self._incident_keys_by_alert: dict[str, str | None] = {}
        self._correlation_timestamps: dict[str, set[datetime]] = {}

    @property
    def history(self) -> tuple[SecurityAlert, ...]:
        """Return the alert history in creation order."""
        return tuple(self.alerts)

    def create_alert(
        self,
        event_ids: Iterable[str],
        timestamp: datetime | str,
        severity: Severity | str,
        description: str,
        location: str | None = None,
        incident_key: str | None = None,
        correlation_key: str | None = None,
        rule_id: str | None = None,
    ) -> SecurityAlert:
        """Create an alert or update an alert already representing the incident.

        An explicit incident key identifies one incident and is deduplicated
        independently of correlation-window timing. Distinct explicit incident
        keys never merge. When no incident key is supplied, alerts sharing a
        correlation key merge if any recorded timestamp is within the inclusive
        correlation window; timestamps are retained to support out-of-order input.
        """
        if isinstance(event_ids, (str, bytes)):
            raise TypeError("event_ids must be an iterable of event ID strings")
        try:
            normalized_event_ids = list(dict.fromkeys(event_ids))
        except TypeError as exc:
            raise TypeError(
                "event_ids must be an iterable of event ID strings"
            ) from exc
        if not normalized_event_ids or any(
            not isinstance(event_id, str) or not event_id.strip()
            for event_id in normalized_event_ids
        ):
            raise ValueError("An alert requires non-empty event IDs")
        normalized_event_ids = [event_id.strip() for event_id in normalized_event_ids]
        alert_timestamp = parse_timestamp(timestamp)
        alert_severity = _normalize_severity(severity)
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Alert description must be non-empty")
        if incident_key is not None and (
            not isinstance(incident_key, str) or not incident_key.strip()
        ):
            raise ValueError("incident_key must be a non-empty string")
        if correlation_key is not None and (
            not isinstance(correlation_key, str) or not correlation_key.strip()
        ):
            raise ValueError("correlation_key must be a non-empty string")
        if rule_id is not None and (
            not isinstance(rule_id, str) or not rule_id.strip()
        ):
            raise ValueError("rule_id must be a non-empty string")

        incident_key = incident_key.strip() if incident_key is not None else None
        correlation_key = (
            correlation_key.strip() if correlation_key is not None else None
        )
        rule_id = rule_id.strip() if rule_id is not None else None

        existing = (
            self._incident_alerts.get(incident_key)
            if incident_key is not None
            else None
        )
        if (
            existing is None
            and incident_key is None
            and correlation_key is not None
        ):
            for candidate in reversed(self.alerts):
                if self._correlation_keys.get(candidate.id) != correlation_key:
                    continue
                if self._incident_keys_by_alert.get(candidate.id) is not None:
                    continue
                known_timestamps = self._correlation_timestamps[candidate.id]
                if any(
                    abs(alert_timestamp - known_timestamp) <= self.correlation_window
                    for known_timestamp in known_timestamps
                ):
                    existing = candidate
                    break

        if existing is not None:
            for event_id in normalized_event_ids:
                if event_id not in existing.event_ids:
                    existing.event_ids.append(event_id)
            if _SEVERITY_RANK[alert_severity] > _SEVERITY_RANK[existing.severity]:
                existing.severity = alert_severity
            if alert_timestamp > existing.timestamp:
                existing.timestamp = alert_timestamp
            self._correlation_timestamps[existing.id].add(alert_timestamp)
            if description.strip() not in existing.description.split("; "):
                existing.description = f"{existing.description}; {description.strip()}"
            if existing.location is None:
                existing.location = location
            if existing.rule_id is None:
                existing.rule_id = rule_id
            return existing

        alert = SecurityAlert(
            event_ids=normalized_event_ids,
            timestamp=alert_timestamp,
            severity=alert_severity,
            description=description,
            location=location,
            rule_id=rule_id,
        )
        self.alerts.append(alert)
        self._incident_keys_by_alert[alert.id] = incident_key
        self._correlation_timestamps[alert.id] = {alert_timestamp}
        if incident_key is not None:
            self._incident_alerts[incident_key] = alert
        if correlation_key is not None:
            self._correlation_keys[alert.id] = correlation_key
        return alert

    def acknowledge(
        self,
        alert_id: str,
        acknowledged_at: datetime | str | None = None,
    ) -> SecurityAlert:
        """Acknowledge an alert, retaining the first acknowledgement timestamp."""
        for alert in self.alerts:
            if alert.id == alert_id:
                if not alert.acknowledged:
                    alert.acknowledged = True
                    alert.acknowledged_at = parse_timestamp(
                        acknowledged_at or datetime.now(timezone.utc)
                    )
                return alert
        raise KeyError(f"Unknown alert ID: {alert_id!r}")

    def clear(self) -> None:
        """Clear alert history and duplicate/correlation registries."""
        self.alerts.clear()
        self._incident_alerts.clear()
        self._correlation_keys.clear()
        self._incident_keys_by_alert.clear()
        self._correlation_timestamps.clear()
