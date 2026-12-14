export type SourceType = "SIMULATED" | "REAL_DETECTION" | string;

export interface SessionRecord {
  id: string;
  name: string;
  source_type: SourceType;
  status: string;
  started_at: string;
  ended_at: string | null;
  incomplete_notes: string;
}

export interface OverviewRecord {
  frames: number;
  observations: number;
  incidents: number;
  active_incidents: number;
  alerts: number;
  vehicle_entries: number;
  frames_without_telemetry: number;
}

export interface IncidentRecord {
  id: string;
  session_id: string;
  object_type: string;
  track_id: string | null;
  timestamp: string;
  last_seen_at: string;
  description: string;
  location: string | null;
  latitude: number | null;
  longitude: number | null;
  detection_count: number;
  status: string;
  severity: string | null;
  triggering_location: string | null;
  rule_ids: string | null;
  evidence_frame_ids: string | null;
}

export interface AlertRecord {
  id: string;
  session_id: string;
  rule_id: string;
  severity: string;
  timestamp: string;
  description: string;
  location: string | null;
  acknowledged: boolean;
  incident_ids: string | null;
  evidence_frame_ids: string | null;
}

export interface FrameRecord {
  id: string;
  session_id: string;
  frame_index: number;
  timestamp: string;
  source: string | null;
  description: string;
  provenance: SourceType;
  object_types: string | null;
  observation_provenance: string | null;
  incident_ids: string | null;
  telemetry_context: string | null;
}

export interface DemoSessionResponse {
  session: SessionRecord;
  source_type: SourceType;
  overview: OverviewRecord;
  incidents: IncidentRecord[];
  alerts: AlertRecord[];
  frames: FrameRecord[];
}

export interface SessionOverviewResponse {
  session_id: string;
  source_type: SourceType;
  overview: OverviewRecord;
}

export interface IncidentTimelineResponse {
  session_id: string;
  source_type: SourceType;
  items: IncidentRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface IncidentDetailResponse {
  session_id: string;
  source_type: SourceType;
  detail: {
    incident: Pick<
      IncidentRecord,
      | "id"
      | "session_id"
      | "object_type"
      | "timestamp"
      | "last_seen_at"
      | "description"
      | "detection_count"
      | "status"
    > &
      Partial<
        Pick<
          IncidentRecord,
          | "track_id"
          | "location"
          | "latitude"
          | "longitude"
          | "severity"
          | "triggering_location"
          | "rule_ids"
          | "evidence_frame_ids"
        >
      >;
    frames: Array<
      Pick<
        FrameRecord,
        | "id"
        | "session_id"
        | "frame_index"
        | "timestamp"
        | "source"
        | "description"
        | "provenance"
      > & {
        observation_provenance: string | null;
        object_types?: string | null;
        incident_ids?: string | null;
        telemetry_context?: string | null;
      }
    >;
    telemetry: Array<{
      id: string;
      session_id: string;
      timestamp: string;
      latitude: number;
      longitude: number;
      altitude: number;
      location: string | null;
      provenance: SourceType;
    }>;
    alerts: Array<
      Pick<
        AlertRecord,
        | "id"
        | "session_id"
        | "rule_id"
        | "severity"
        | "timestamp"
        | "description"
        | "location"
        | "acknowledged"
      >
    >;
  };
}

export interface FrameListResponse {
  session_id: string;
  source_type: SourceType;
  items: FrameRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface AlertListResponse {
  session_id: string;
  source_type: SourceType;
  items: AlertRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface AlertAcknowledgeResponse {
  session_id: string;
  source_type: SourceType;
  alert: AlertRecord;
}

export interface AnalystQueryResponse {
  session_id: string;
  source_type: SourceType;
  supported: boolean;
  intent: string | null;
  answer: string;
  records: Array<Record<string, unknown>>;
}

export interface SessionReportResponse {
  session_id: string;
  source_type: SourceType;
  frames_processed: number;
  object_observations: number;
  distinct_incidents: number;
  vehicle_intrusions: number;
  alerts_by_severity: Record<string, number>;
  important_events: Array<{
    incident_id: string;
    timestamp: string;
    object_type: string;
    location: string | null;
    severity: string | null;
    evidence_frame_ids: string;
  }>;
  missing_data: string[];
  alerts: AlertRecord[];
}

export interface IncidentFilters {
  object_type?: string;
  severity?: string;
  start?: string;
  end?: string;
  limit?: number;
  offset?: number;
}

export interface FrameFilters {
  q?: string;
  provenance?: string;
  object_type?: string;
  limit?: number;
  offset?: number;
}

export interface AlertFilters {
  severity?: string;
  acknowledged?: boolean;
  limit?: number;
  offset?: number;
}
