import type {
  AlertAcknowledgeResponse,
  AlertFilters,
  AlertListResponse,
  AnalystQueryResponse,
  DemoSessionResponse,
  FrameFilters,
  FrameListResponse,
  IncidentDetailResponse,
  IncidentFilters,
  IncidentTimelineResponse,
  SessionReportResponse,
} from "@/lib/types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/+$/, "") ?? "";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function queryString(values: object): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1${path}`, {
      ...init,
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      `Could not reach the API at ${API_BASE_URL || "the current origin"}. Check that the backend is running.`,
    );
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload: unknown = await response.json();
      if (
        typeof payload === "object" &&
        payload !== null &&
        "detail" in payload &&
        typeof payload.detail === "string"
      ) {
        detail = payload.detail;
      }
    } catch {
      // The response body is optional for HTTP errors.
    }
    throw new ApiError(detail, response.status);
  }

  return (await response.json()) as T;
}

export const api = {
  runDemo: (signal?: AbortSignal) =>
    request<DemoSessionResponse>("/demo/run", { method: "POST", signal }),

  incidents: (
    sessionId: string,
    filters: IncidentFilters = {},
    signal?: AbortSignal,
  ) =>
    request<IncidentTimelineResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/incidents${queryString(filters)}`,
      { signal },
    ),

  incident: (sessionId: string, incidentId: string, signal?: AbortSignal) =>
    request<IncidentDetailResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/incidents/${encodeURIComponent(incidentId)}`,
      { signal },
    ),

  frames: (
    sessionId: string,
    filters: FrameFilters = {},
    signal?: AbortSignal,
  ) =>
    request<FrameListResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/frames${queryString(filters)}`,
      { signal },
    ),

  alerts: (
    sessionId: string,
    filters: AlertFilters = {},
    signal?: AbortSignal,
  ) =>
    request<AlertListResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/alerts${queryString(filters)}`,
      { signal },
    ),

  acknowledgeAlert: (sessionId: string, alertId: string) =>
    request<AlertAcknowledgeResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/alerts/${encodeURIComponent(alertId)}/acknowledge`,
      { method: "POST" },
    ),

  askAnalyst: (
    sessionId: string,
    question: string,
    signal?: AbortSignal,
  ) =>
    request<AnalystQueryResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/analyst/query`,
      {
        method: "POST",
        body: JSON.stringify({ question }),
        signal,
      },
    ),

  report: (sessionId: string, signal?: AbortSignal) =>
    request<SessionReportResponse>(
      `/sessions/${encodeURIComponent(sessionId)}/report`,
      { signal },
    ),
};
