"""Evidence-first Streamlit command centre for drone security monitoring."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

import pandas as pd
import streamlit as st

from database.db import Database
from data.demo_scenario import SESSION_ID
from services.insight_service import InsightService
from services.monitoring_service import MonitoringService


st.set_page_config(
    page_title="Drone Security Analyst",
    page_icon="🛰️",
    layout="wide",
    initial_sidebar_state="auto",
)


def _safe(value: object) -> str:
    return escape(str(value if value is not None else ""), quote=True)


def _utc_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
        timezone.utc
    ).replace(tzinfo=None)


_SEVERITY_STYLE = {
    "CRITICAL": ("#ff5b67", "rgba(255, 91, 103, .12)", "rgba(255, 91, 103, .42)"),
    "HIGH": ("#ff9b72", "rgba(255, 155, 114, .12)", "rgba(255, 155, 114, .4)"),
    "MEDIUM": ("#f4c66b", "rgba(244, 198, 107, .11)", "rgba(244, 198, 107, .36)"),
    "LOW": ("#70c6df", "rgba(112, 198, 223, .1)", "rgba(112, 198, 223, .34)"),
    "INFO": ("#a7b9cc", "rgba(167, 185, 204, .09)", "rgba(167, 185, 204, .3)"),
}

_NAV_ITEMS = (
    "Overview",
    "Incident timeline",
    "Evidence explorer",
    "Incident detail",
    "Security alerts",
    "Analyst",
    "Session report",
)

pending_page = st.session_state.pop("pending_dashboard_section", None)
if pending_page in _NAV_ITEMS:
    st.session_state["dashboard_section"] = pending_page


def _severity_badge(severity: str | None) -> str:
    label = (severity or "UNRATED").upper()
    foreground, background, border = _SEVERITY_STYLE.get(
        label, ("#a7b9cc", "rgba(167,185,204,.08)", "rgba(167,185,204,.25)")
    )
    return (
        f'<span class="severity-badge" style="color:{foreground};background:{background};'
        f'border-color:{border}">{_safe(label)}</span>'
    )


def _provenance_badge(value: str | None) -> str:
    label = (value or "UNSPECIFIED").upper()
    if label == "SIMULATED":
        color, background, border = "#f3c66b", "rgba(109,76,15,.2)", "rgba(243,198,107,.34)"
    elif label == "REAL_DETECTION":
        color, background, border = "#6bd5d0", "rgba(17,92,91,.18)", "rgba(107,213,208,.35)"
    else:
        color, background, border = "#a7b9cc", "rgba(167,185,204,.08)", "rgba(167,185,204,.25)"
    return (
        f'<span class="source-badge" style="color:{color};background:{background};'
        f'border-color:{border}">{_safe(label.replace("_", " "))}</span>'
    )


def _render_severity_distribution(counts: dict[str, int]) -> None:
    maximum = max(counts.values(), default=0)
    for severity in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
        count = counts.get(severity, 0)
        foreground = _SEVERITY_STYLE[severity][0]
        width = (count / maximum * 100) if maximum else 0
        st.markdown(
            f'<div class="distribution-row"><span>{_severity_badge(severity)}</span>'
            f'<div class="distribution-track"><div class="distribution-fill" '
            f'style="width:{width:.1f}%;background:{foreground}"></div></div>'
            f'<span class="distribution-count">{count}</span></div>',
            unsafe_allow_html=True,
        )


st.markdown(
    """
    <style>
    :root { color-scheme: dark; }
    .stApp {
        background:
            radial-gradient(ellipse at 82% -8%, rgba(32, 75, 96, .24), transparent 34%),
            linear-gradient(145deg, #09111b 0%, #0b1420 48%, #09121c 100%);
        color: #e4edf5;
    }
    .block-container { max-width: 1540px; padding: 1.25rem 2rem 3rem; }
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0c1622 0%, #0a131e 100%);
        border-right: 1px solid #203040;
    }
    section[data-testid="stSidebar"] > div { padding-top: 1.25rem; }
    h1, h2, h3 { letter-spacing: -.035em; color: #edf5fb; }
    h1 { font-size: clamp(1.7rem, 3vw, 2.45rem) !important; }
    h2 { font-size: 1.4rem !important; }
    h3 { font-size: 1.06rem !important; }
    .eyebrow {
        color: #68cad2; font-size: .69rem; font-weight: 750;
        letter-spacing: .17em; text-transform: uppercase;
    }
    .masthead {
        display: flex; justify-content: space-between; align-items: flex-start; gap: 1.5rem;
        border-bottom: 1px solid #213344; padding: .2rem 0 1.2rem; margin-bottom: 1.25rem;
    }
    .masthead-copy { color: #91a5b8; font-size: .91rem; margin-top: -.25rem; }
    .masthead-status { text-align: right; padding-top: .55rem; min-width: 180px; }
    .brand-mark {
        display: inline-flex; align-items: center; justify-content: center;
        width: 34px; height: 34px; margin-right: .55rem; border: 1px solid #2e7180;
        border-radius: 9px; color: #77d7de; background: rgba(36, 104, 119, .18);
        font: 800 .72rem/1 system-ui; letter-spacing: .04em;
    }
    .source-badge, .severity-badge {
        display: inline-block; border: 1px solid; border-radius: 999px;
        padding: .25rem .55rem; font-size: .64rem; font-weight: 800;
        letter-spacing: .09em; line-height: 1.3; white-space: nowrap;
    }
    .session-badge {
        display: inline-block; padding: .32rem .62rem; border-radius: 999px;
        color: #7bd5cf; background: rgba(34, 111, 101, .15);
        border: 1px solid rgba(95, 190, 174, .3);
        font: 750 .66rem/1.3 system-ui; letter-spacing: .1em;
    }
    .panel {
        border: 1px solid #243749; border-radius: 13px;
        background: linear-gradient(145deg, rgba(17, 30, 44, .92), rgba(13, 24, 37, .88));
        padding: 1rem 1.1rem; margin: .35rem 0 .8rem;
        transition: border-color .18s ease, transform .18s ease;
    }
    .panel:hover { border-color: #356071; transform: translateY(-1px); }
    .panel-title { color: #e3edf5; font-weight: 720; font-size: .96rem; }
    .panel-subtitle, .muted { color: #8da1b4; font-size: .82rem; }
    .evidence-id { color: #8ddde0; font: .78rem/1.4 ui-monospace, SFMono-Regular, Consolas, monospace; }
    .evidence-description { color: #d3dee8; line-height: 1.52; margin: .55rem 0; }
    .distribution-row { display: grid; grid-template-columns: 86px minmax(60px, 1fr) 24px;
        align-items: center; gap: .7rem; margin: .7rem 0; }
    .distribution-track { height: 7px; overflow: hidden; border-radius: 999px; background: #1b2b39; }
    .distribution-fill { height: 100%; border-radius: 999px; transition: width .28s ease; }
    .distribution-count { color: #d6e2eb; font: 700 .83rem/1 system-ui; text-align: right; }
    div[data-testid="stMetric"] {
        min-height: 104px; background: rgba(15, 27, 40, .9);
        border: 1px solid #233849; border-radius: 12px; padding: .8rem 1rem;
        transition: border-color .18s ease, transform .18s ease;
    }
    div[data-testid="stMetric"]:hover { border-color: #3b7984; transform: translateY(-2px); }
    div[data-testid="stMetricLabel"] { color: #90a6b8; font-size: .77rem; }
    div[data-testid="stMetricValue"] { color: #e8f4fa; font-weight: 720; }
    div[data-testid="stRadio"] > div { gap: .28rem; }
    div[data-testid="stRadio"] label {
        border-radius: 8px; padding: .45rem .62rem; transition: background .16s ease, color .16s ease;
    }
    div[data-testid="stRadio"] label:hover { background: rgba(74, 151, 164, .12); }
    div.stButton > button {
        border: 1px solid #2c5361; border-radius: 8px; color: #c8e8ed;
        background: rgba(26, 62, 73, .22); transition: all .17s ease;
    }
    div.stButton > button:hover {
        color: #f0ffff; border-color: #5bbbc5; background: rgba(35, 101, 112, .32);
        transform: translateY(-1px);
    }
    div[data-testid="stExpander"] { border-color: #263b4d; border-radius: 10px; }
    [data-testid="stDataFrame"] { border: 1px solid #243749; border-radius: 10px; }
    div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {
        border-color: #2b4154; background: #101c29;
    }
    @media (max-width: 760px) {
        .block-container { padding: .85rem .8rem 2rem; }
        .masthead { flex-direction: column; gap: .4rem; }
        .masthead-status { text-align: left; padding-top: 0; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

database = Database()
monitoring = MonitoringService(database)
insights = InsightService(database)

with st.sidebar:
    st.markdown(
        '<div><span class="brand-mark">DS</span><span class="eyebrow">FLYTBASE / SECURITY</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown("### Operations console")
    st.caption("Evidence-led monitoring workspace")
    active_page = st.radio(
        "Workspace",
        _NAV_ITEMS,
        key="dashboard_section",
        label_visibility="collapsed",
    )
    st.divider()
    st.markdown("**SESSION SOURCE**")
    st.markdown(_provenance_badge("SIMULATED"), unsafe_allow_html=True)
    st.caption("Authored scenario data. No live feed or real-time drone connection.")
    st.markdown("**DETECTION PIPELINE**")
    st.markdown(
        '<span class="source-badge" style="color:#91a5b8;background:rgba(167,185,204,.05);'
        'border-color:rgba(167,185,204,.22)">REAL DETECTION · OFFLINE</span>',
        unsafe_allow_html=True,
    )
    st.caption("No detector is configured to produce real detections.")
    st.divider()
    if st.button("Refresh persisted session", width="stretch"):
        st.session_state.pop("analyst_response", None)
        st.rerun()

try:
    with st.spinner("Loading persisted session and linked evidence…"):
        session_data = monitoring.run_demo_session()
        summary = insights.session_summary(SESSION_ID)
except Exception as exc:
    st.error(f"Could not load the monitoring session: {exc}")
    st.stop()

session = session_data["session"]
overview = session_data["overview"]
incidents = session_data["incidents"]
alerts = session_data["alerts"]
frames = session_data["frames"]
latest_frame = frames[-1] if frames else None
telemetry_coverage = overview["frames"] - overview["frames_without_telemetry"]

head_left, head_right = st.columns([4, 1.2])
with head_left:
    st.markdown('<div class="eyebrow">Evidence-driven incident intelligence</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="masthead"><div><h1><span class="brand-mark">DS</span>'
        f'Drone Security Analyst</h1><div class="masthead-copy">{_safe(session["name"])}'
        f' &nbsp;·&nbsp; Session <span class="evidence-id">{_safe(session["id"])}</span>'
        f'</div></div></div>',
        unsafe_allow_html=True,
    )
with head_right:
    st.markdown(
        f'<div class="masthead-status"><span class="session-badge">'
        f'{_safe(session["status"])} / SIMULATED</span><br>'
        f'<span class="muted">Persisted local session</span></div>',
        unsafe_allow_html=True,
    )


def _go_to_incident(incident_id: str) -> None:
    st.session_state["selected_incident_id"] = incident_id
    st.session_state["pending_dashboard_section"] = "Incident detail"
    st.rerun()


def _render_incident_header(incident: dict) -> None:
    severity = incident.get("severity")
    st.markdown(
        f'<div class="panel"><div>{_severity_badge(severity)} &nbsp;'
        f'{_provenance_badge(session["source_type"])}</div>'
        f'<div class="panel-title" style="margin-top:.65rem">'
        f'{_safe(incident["object_type"].title())} · '
        f'{_safe(incident.get("triggering_location") or incident.get("location") or "Location unavailable")}'
        f'</div><div class="evidence-id">{_safe(incident["id"])}</div>'
        f'<div class="panel-subtitle">{_safe(incident["timestamp"])} UTC · '
        f'{_safe(incident["detection_count"])} observation(s)</div>'
        f'<p class="evidence-description">{_safe(incident["description"])}</p>'
        f'<span class="muted">Rule: {_safe(incident.get("rule_ids") or "No alert rule matched")} '
        f'&nbsp;·&nbsp; Evidence: {_safe(incident.get("evidence_frame_ids") or "none")}</span></div>',
        unsafe_allow_html=True,
    )


def _render_incident_details(incident_id: str) -> None:
    detail = database.get_incident_details(incident_id)
    if detail is None:
        st.warning("That incident is not present in the current session.")
        return
    incident = detail["incident"]
    _render_incident_header(incident)
    left, right = st.columns([1.1, 1])
    with left:
        st.markdown("#### Rule and alert history")
        if detail["alerts"]:
            for alert in detail["alerts"]:
                st.markdown(
                    f'<div class="panel">{_severity_badge(alert["severity"])} '
                    f'<span class="evidence-id">{_safe(alert["rule_id"])}</span>'
                    f'<p class="evidence-description">{_safe(alert["description"])}</p>'
                    f'<span class="muted">{_safe(alert["timestamp"])} · Alert '
                    f'<span class="evidence-id">{_safe(alert["id"])}</span></span></div>',
                    unsafe_allow_html=True,
                )
        else:
            st.info("No security rule generated an alert for this incident.")
        st.markdown("#### Related drone telemetry")
        if detail["telemetry"]:
            telemetry_frame = pd.DataFrame(detail["telemetry"])[
                ["timestamp", "location", "latitude", "longitude", "altitude", "provenance"]
            ].rename(columns={
                "timestamp": "Timestamp (UTC)",
                "location": "Reported location",
                "latitude": "Latitude",
                "longitude": "Longitude",
                "altitude": "Altitude (m)",
                "provenance": "Source",
            })
            st.dataframe(telemetry_frame, width="stretch", hide_index=True)
        else:
            st.info("No telemetry is linked to this incident.")
    with right:
        st.markdown("#### Supporting frame history")
        if detail["frames"]:
            for frame in detail["frames"]:
                source = frame.get("observation_provenance") or frame.get("provenance")
                with st.expander(f'{frame["timestamp"]} · {frame["id"]}'):
                    st.markdown(_provenance_badge(source), unsafe_allow_html=True)
                    st.write(frame["description"])
                    st.caption(f'Frame source: {frame["source"] or "not recorded"}')
        else:
            st.info("No supporting frames are linked.")


if active_page == "Overview":
    st.markdown("## Operational overview")
    st.caption(
        "Session status and evidence counts are read from the local database. "
        "The current source is a fixed simulated scenario, not a live feed."
    )
    kpis = st.columns(5)
    kpis[0].metric("Frames processed", overview["frames"])
    kpis[1].metric("Object observations", overview["observations"])
    kpis[2].metric("Distinct incidents", overview["incidents"])
    kpis[3].metric("Security alerts", overview["alerts"])
    kpis[4].metric("Vehicle entries", overview["vehicle_entries"])

    left, right = st.columns([1, 1.15])
    with left:
        st.markdown("### Alert severity")
        _render_severity_distribution(summary["alerts_by_severity"])
        st.caption("Counts include only alerts stored for this monitoring session.")
    with right:
        st.markdown("### Drone telemetry status")
        if overview["frames"] and telemetry_coverage == overview["frames"]:
            st.markdown(
                f'<div class="panel"><span class="session-badge">TELEMETRY ASSOCIATED</span> '
                f'{_provenance_badge(session["source_type"])}'
                '<p class="panel-title" style="margin-top:.7rem">Session telemetry available</p>'
                f'<p class="panel-subtitle">{telemetry_coverage} / {overview["frames"]} frames linked'
                f' &nbsp;·&nbsp; {_safe(session["source_type"])} telemetry</p></div>',
                unsafe_allow_html=True,
            )
        elif telemetry_coverage:
            st.warning(
                f"Telemetry is associated with {telemetry_coverage} of {overview['frames']} frames."
            )
        else:
            st.info("No telemetry is associated with this session.")
        if latest_frame:
            st.markdown(
                f'<div class="panel"><div class="panel-subtitle">LATEST RECORDED CONTEXT</div>'
                f'<div class="panel-title">{_safe(latest_frame["timestamp"])}</div>'
                f'<p class="evidence-description">{_safe(latest_frame["telemetry_context"] or "No linked telemetry")}</p>'
                f'<span class="muted">This is persisted scenario telemetry, not a live aircraft connection.</span></div>',
                unsafe_allow_html=True,
            )

    st.markdown("### Recent activity")
    if alerts:
        for alert in sorted(alerts, key=lambda row: row["timestamp"], reverse=True)[:5]:
            incident_ids = (alert.get("incident_ids") or "").split(",")
            incident_id = incident_ids[0].strip() if incident_ids and incident_ids[0] else None
            row_left, row_right = st.columns([5, 1])
            with row_left:
                st.markdown(
                    f'<div class="panel">{_severity_badge(alert["severity"])} &nbsp;'
                    f'<span class="evidence-id">{_safe(alert["rule_id"])}</span>'
                    f'<p class="evidence-description">{_safe(alert["description"])}</p>'
                    f'<span class="muted">{_safe(alert["timestamp"])} · '
                    f'{_safe(alert["location"] or "Location unavailable")} · Evidence '
                    f'{_safe(alert["evidence_frame_ids"] or "none")}</span></div>',
                    unsafe_allow_html=True,
                )
            with row_right:
                if incident_id and st.button("Inspect", key=f"overview_{alert['id']}"):
                    _go_to_incident(incident_id)
    else:
        st.info("No recent activity is recorded for this session.")

elif active_page == "Incident timeline":
    st.markdown("## Incident timeline")
    st.caption("Filter persisted incidents by object type, alert severity, and UTC observation time.")
    if not incidents:
        st.info("No incidents are available for this session.")
    else:
        times = [_utc_datetime(row["timestamp"]) for row in incidents]
        minimum, maximum = min(times), max(times)
        if minimum == maximum:
            maximum = minimum + timedelta(seconds=1)
        filter_columns = st.columns([1, 1, 2])
        with filter_columns[0]:
            object_filter = st.selectbox(
                "Event type",
                ["All types"] + sorted({row["object_type"] for row in incidents}),
            )
        with filter_columns[1]:
            severity_filter = st.selectbox(
                "Severity",
                ["All severities"] + [name for name in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")
                                      if any(row.get("severity") == name for row in incidents)],
            )
        with filter_columns[2]:
            time_window = st.slider(
                "Observation window (UTC)",
                min_value=minimum,
                max_value=maximum,
                value=(minimum, maximum),
                step=timedelta(seconds=30),
                format="HH:mm:ss",
                key="timeline_window",
            )
        filtered = [
            row for row in incidents
            if (object_filter == "All types" or row["object_type"] == object_filter)
            and (severity_filter == "All severities" or row.get("severity") == severity_filter)
            and time_window[0] <= _utc_datetime(row["timestamp"]) <= time_window[1]
        ]
        st.caption(f"{len(filtered)} incident(s) match the selected filters.")
        if not filtered:
            st.info("No incidents match this combination of filters.")
        else:
            for incident in filtered:
                _render_incident_header(incident)
                if st.button("Open incident detail", key=f"timeline_{incident['id']}"):
                    _go_to_incident(incident["id"])

elif active_page == "Evidence explorer":
    st.markdown("## Evidence explorer")
    st.caption(
        "Search indexed frame descriptions and inspect linked observations, provenance, "
        "telemetry, and incidents. The demo contains descriptions, not video imagery."
    )
    search_columns = st.columns([2, 1])
    with search_columns[0]:
        frame_query = st.text_input(
            "Search frames",
            placeholder="Object type, timestamp, incident ID, frame ID, or description",
            key="evidence_search",
        )
    with search_columns[1]:
        provenance_filter = st.selectbox(
            "Provenance",
            ["All sources", "SIMULATED", "REAL_DETECTION"],
            key="evidence_provenance",
        )
    matching = database.search_frames(SESSION_ID, frame_query)
    object_filter = st.selectbox(
        "Object type",
        ["All objects"] + sorted({
            object_type
            for frame in matching
            for object_type in (frame.get("object_types") or "").split(", ")
            if object_type
        }),
    )
    if provenance_filter != "All sources":
        matching = [
            row for row in matching
            if provenance_filter in (row.get("observation_provenance") or row["provenance"])
        ]
    if object_filter != "All objects":
        matching = [
            row for row in matching
            if object_filter in (row.get("object_types") or "").split(", ")
        ]
    st.caption(f"{len(matching)} frame(s) · source and observation provenance are shown per record.")
    if not matching:
        st.info("No frame evidence matches the current filters.")
    else:
        gallery = st.columns(2)
        for index, frame in enumerate(matching):
            with gallery[index % 2]:
                st.markdown(
                    f'<div class="panel">{_provenance_badge(frame.get("observation_provenance") or frame["provenance"])}'
                    f'<div class="evidence-id" style="margin-top:.55rem">{_safe(frame["id"])}</div>'
                    f'<div class="panel-subtitle">{_safe(frame["timestamp"])} UTC · '
                    f'{_safe(frame.get("object_types") or "No object observation")}</div>'
                    f'<p class="evidence-description">{_safe(frame["description"])}</p>'
                    f'<span class="muted">Telemetry: {_safe(frame.get("telemetry_context") or "not associated")}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                with st.expander("Expand evidence details", expanded=False):
                    st.write(f'Frame source: {frame["source"] or "not recorded"}')
                    st.write(f'Frame provenance: {frame["provenance"]}')
                    st.write(f'Observation provenance: {frame.get("observation_provenance") or "No observations"}')
                    st.write(f'Linked incident IDs: {frame.get("incident_ids") or "None"}')
                    incident_ids = (frame.get("incident_ids") or "").split(",")
                    incident_id = incident_ids[0].strip() if incident_ids and incident_ids[0] else None
                    if incident_id and st.button("Open linked incident", key=f"frame_{frame['id']}"):
                        _go_to_incident(incident_id)

elif active_page == "Incident detail":
    st.markdown("## Incident detail")
    st.caption("Reconstruct the rule outcome from its persisted event history and linked evidence.")
    if not incidents:
        st.info("No incident details are available.")
    else:
        incident_ids = [row["id"] for row in incidents]
        prior_selection = st.session_state.get("selected_incident_id")
        initial_index = incident_ids.index(prior_selection) if prior_selection in incident_ids else 0
        selected_incident = st.selectbox(
            "Select incident",
            incident_ids,
            index=initial_index,
            key="incident_detail_selector",
        )
        st.session_state["selected_incident_id"] = selected_incident
        _render_incident_details(selected_incident)

elif active_page == "Security alerts":
    st.markdown("## Security alerts")
    st.caption("Review rule-triggered alerts, supporting evidence, and acknowledgement state.")
    if not alerts:
        st.success("No security alerts are stored for this session.")
    else:
        filter_columns = st.columns([1, 1])
        with filter_columns[0]:
            alert_severity_filter = st.multiselect(
                "Severity",
                ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"],
                default=["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"],
            )
        with filter_columns[1]:
            acknowledgement_filter = st.selectbox(
                "Acknowledgement",
                ["All states", "Unacknowledged", "Acknowledged"],
            )
        visible_alerts = [
            alert for alert in alerts
            if alert["severity"] in alert_severity_filter
            and (
                acknowledgement_filter == "All states"
                or (acknowledgement_filter == "Acknowledged" and alert["acknowledged"])
                or (acknowledgement_filter == "Unacknowledged" and not alert["acknowledged"])
            )
        ]
        st.caption(f"{len(visible_alerts)} alert(s) match the selected filters.")
        if not visible_alerts:
            st.info("No alerts match those filters.")
        for alert in visible_alerts:
            with st.container(border=True):
                top_left, top_right = st.columns([5, 1])
                with top_left:
                    st.markdown(
                        f'{_severity_badge(alert["severity"])} &nbsp;'
                        f'<span class="evidence-id">{_safe(alert["rule_id"])}</span> &nbsp;'
                        f'<span class="muted">{_safe(alert["timestamp"])} UTC</span>',
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"**{alert['description']}**")
                    st.caption(
                        f'Alert `{alert["id"]}` · Location {alert["location"] or "unavailable"} · '
                        f'Incidents {alert["incident_ids"] or "none"}'
                    )
                    st.caption(f'Supporting frames: {alert["evidence_frame_ids"] or "none"}')
                with top_right:
                    if alert["acknowledged"]:
                        st.success("Acknowledged")
                    elif st.button("Acknowledge", key=f"ack_{alert['id']}"):
                        database.acknowledge_alert(alert["id"])
                        st.rerun()
                    incident_ids = (alert.get("incident_ids") or "").split(",")
                    incident_id = incident_ids[0].strip() if incident_ids and incident_ids[0] else None
                    if incident_id and st.button("Inspect evidence", key=f"alert_{alert['id']}"):
                        _go_to_incident(incident_id)

elif active_page == "Analyst":
    st.markdown("## Ask the analyst")
    st.caption(
        "Answers are deterministic and backed by stored records. Unsupported questions "
        "are not inferred or completed with generated facts."
    )
    suggested_questions = (
        "How many distinct vehicle intrusion incidents occurred?",
        "Which vehicles were observed?",
        "What happened near the main gate?",
        "Which security alerts were generated?",
        "What was the highest severity incident?",
    )
    st.markdown("#### Suggested queries")
    suggestions = st.columns(3)
    for index, suggested in enumerate(suggested_questions):
        with suggestions[index % 3]:
            short_label = (
                "Count vehicle entries" if index == 0 else
                "Observed vehicle tracks" if index == 1 else
                "Main-gate activity" if index == 2 else
                "List security alerts" if index == 3 else
                "Highest severity"
            )
            if st.button(short_label, key=f"suggested_{index}", width="stretch"):
                st.session_state["analyst_response"] = insights.answer(SESSION_ID, suggested)
                st.session_state["analyst_question_text"] = suggested
    with st.form("analyst_question", clear_on_submit=False):
        question = st.text_input(
            "Question",
            placeholder="Show events between 2026-12-13T10:00:00Z and 2026-12-13T10:05:00Z",
            key="analyst_question_text",
        )
        submitted = st.form_submit_button("Search stored evidence")
    if submitted:
        st.session_state["analyst_response"] = insights.answer(SESSION_ID, question)
    response = st.session_state.get("analyst_response")
    if response:
        st.markdown("#### Answer")
        if response["supported"]:
            st.success(response["answer"])
            if response["records"]:
                st.dataframe(pd.DataFrame(response["records"]), width="stretch", hide_index=True)
                st.caption("Record IDs and evidence references above link to stored session records.")
            else:
                st.info("The database contains no matching records.")
        else:
            st.warning(response["answer"])

elif active_page == "Session report":
    st.markdown("## Session report")
    st.caption("Reproducible summary generated from the persisted session, incident, alert, and evidence records.")
    st.markdown(
        f'{_provenance_badge(summary["source_type"])} &nbsp; '
        f'<span class="evidence-id">{_safe(summary["session_id"])}</span>',
        unsafe_allow_html=True,
    )
    report_metrics = st.columns(4)
    report_metrics[0].metric("Frames", summary["frames_processed"])
    report_metrics[1].metric("Observations", summary["object_observations"])
    report_metrics[2].metric("Distinct incidents", summary["distinct_incidents"])
    report_metrics[3].metric("Vehicle intrusions", summary["vehicle_intrusions"])
    report_left, report_right = st.columns([1, 1.2])
    with report_left:
        st.markdown("### Alerts by severity")
        _render_severity_distribution(summary["alerts_by_severity"])
    with report_right:
        st.markdown("### Important events")
        if summary["important_events"]:
            st.dataframe(
                pd.DataFrame(summary["important_events"])[
                    ["timestamp", "incident_id", "object_type", "location", "severity", "evidence_frame_ids"]
                ].rename(columns={
                    "timestamp": "First observed (UTC)",
                    "incident_id": "Incident ID",
                    "object_type": "Object",
                    "location": "Location",
                    "severity": "Severity",
                    "evidence_frame_ids": "Evidence frames",
                }),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No important events are recorded.")
    st.markdown("### Data completeness")
    for item in summary["missing_data"]:
        st.info(item)

st.divider()
st.caption(
    "Drone Security Analyst · Evidence is session-scoped and provenance-labelled. "
    "This demo does not represent live drone connectivity or real-time video."
)
