"use client";

import Link from "next/link";
import { ArrowLeft, ArrowUpRight, Clock3, MapPin, Shield, Video } from "lucide-react";
import { useParams } from "next/navigation";
import type { ReactNode } from "react";

import { SessionUnavailable } from "@/components/session-unavailable";
import { Card, EmptyState, ErrorState, LoadingState, PanelHeading, ProvenanceBadge, ProvenanceNotice, SectionHeading, SeverityBadge } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import { formatDate, humanize } from "@/lib/format";
import type { FrameRecord, IncidentRecord, IncidentDetailResponse } from "@/lib/types";
import { useRemoteData } from "@/lib/use-remote-data";

interface IncidentPageData {
  detailResponse: IncidentDetailResponse;
  timelineRecord: IncidentRecord | null;
  evidenceFrames: FrameRecord[];
}

export default function IncidentDetailsPage() {
  const { incidentId } = useParams<{ incidentId: string }>();
  const { sessionData } = useSession();
  const sessionId = sessionData?.session.id;
  const detail = useRemoteData(
    (signal) =>
      sessionId && incidentId
        ? Promise.all([
            api.incident(sessionId, incidentId, signal),
            api.incidents(sessionId, { limit: 100 }, signal),
            api.frames(sessionId, { q: incidentId, limit: 100 }, signal),
          ]).then(([detailResponse, timeline, frameResults]) => ({
            detailResponse,
            timelineRecord:
              timeline.items.find((item) => item.id === incidentId) ?? null,
            evidenceFrames: frameResults.items.filter((frame) =>
              (frame.incident_ids ?? "")
                .split(",")
                .map((id) => id.trim())
                .includes(incidentId),
            ),
          }))
        : Promise.reject(new Error("An incident or session identifier is missing.")),
    [sessionId, incidentId],
  );

  if (!sessionId) return <SessionUnavailable />;
  if (detail.loading) return <LoadingState label="Loading linked incident evidence" />;
  if (detail.error) {
    return (
      <div className="space-y-5">
        <SectionHeading eyebrow="Incident detail" title="Record unavailable" />
        <ErrorState message={detail.error} onRetry={detail.reload} />
        <Link href="/incidents" className="inline-flex items-center gap-2 text-xs font-semibold text-cyan hover:text-cyan/80">
          <ArrowLeft size={14} /> Back to incident timeline
        </Link>
      </div>
    );
  }
  const incidentData = detail.data;
  if (!incidentData) return <LoadingState />;

  const { detail: incidentDetail } = incidentData.detailResponse;
  const incident = incidentData.timelineRecord ?? incidentDetail.incident;
  const frames = incidentData.evidenceFrames.length
    ? incidentData.evidenceFrames
    : incidentDetail.frames;
  const { telemetry, alerts } = incidentDetail;

  return (
    <div>
      <Link href="/incidents" className="mb-5 inline-flex items-center gap-2 text-[11px] font-semibold text-slate-400 transition hover:text-cyan">
        <ArrowLeft size={14} /> Incident timeline
      </Link>
      <SectionHeading
        eyebrow="Event reconstruction / persisted records"
        title={`${humanize(incident.object_type)} incident`}
        description="Review the linked rule outcomes, frame metadata, and associated telemetry recorded for this incident."
        action={<ProvenanceBadge source={incidentData.detailResponse.source_type} />}
      />

      <ProvenanceNotice text="This record belongs to a fixed simulated scenario. Frame entries are text metadata, not video imagery; telemetry is persisted scenario data, not a live feed." />

      <Card className="mt-5 overflow-hidden">
        <div className="border-b border-edge bg-[linear-gradient(110deg,rgba(251,113,133,.055),transparent_58%)] p-5 sm:p-6">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
            <div className="max-w-3xl">
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={incident.severity} />
                <span className="rounded-full border border-edge px-2.5 py-1 text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                  {humanize(incident.status)}
                </span>
                <span className="font-mono text-[9px] text-slate-500">{incident.id}</span>
              </div>
              <h2 className="mt-3 text-[19px] font-semibold tracking-tight text-slate-100">
                {incident.triggering_location ?? incident.location ?? "Location unavailable"}
              </h2>
              <p className="mt-2 text-[13px] leading-6 text-slate-400">{incident.description}</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:min-w-[290px] lg:grid-cols-1">
              <MetaItem icon={<Clock3 size={14} />} label="First observed" value={`${formatDate(incident.timestamp)} UTC`} />
              <MetaItem icon={<MapPin size={14} />} label="Rule" value={incident.rule_ids || "No alert rule matched"} />
            </div>
          </div>
          <div className="mt-5 grid gap-2 border-t border-edge/70 pt-4 sm:grid-cols-3">
            <MiniValue label="Observations" value={String(incident.detection_count)} />
            <MiniValue label="Track reference" value={incident.track_id || "Not recorded"} />
            <MiniValue label="Last seen" value={`${formatDate(incident.last_seen_at)} UTC`} />
          </div>
        </div>
      </Card>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card className="overflow-hidden">
          <PanelHeading title="Rule & alert history" detail="Alert records directly associated with this incident." />
          {alerts.length ? (
            <div className="divide-y divide-edge/80">
              {alerts.map((alert) => (
                <div className="p-4 sm:p-5" key={alert.id}>
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge severity={alert.severity} />
                    <ProvenanceBadge source={incidentData.detailResponse.source_type} compact />
                    <span className="font-mono text-[9px] text-slate-500">{alert.rule_id}</span>
                  </div>
                  <p className="mt-2.5 text-[12px] leading-5 text-slate-300">{alert.description}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[9px] text-slate-500">
                    <span>{formatDate(alert.timestamp)} UTC</span>
                    <span>{alert.acknowledged ? "Acknowledged" : "Unacknowledged"}</span>
                    <span className="font-mono">{alert.id}</span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState title="No rule alert was linked" description="The incident record is present, but no persisted alert is associated with it." />
          )}
        </Card>

        <Card className="overflow-hidden">
          <PanelHeading title="Associated telemetry" detail="Stored coordinate and altitude records linked by the existing processor." />
          {telemetry.length ? (
            <div className="divide-y divide-edge/80">
              {telemetry.map((point) => (
                <div key={point.id} className="grid gap-2 px-4 py-4 sm:grid-cols-[1.2fr_1fr_auto] sm:items-center sm:px-5">
                  <div>
                    <div className="text-[11px] font-medium text-slate-300">{point.location || "Location not recorded"}</div>
                    <div className="mt-1 font-mono text-[9px] text-slate-500">{formatDate(point.timestamp)} UTC</div>
                  </div>
                  <div className="text-[10px] leading-5 text-slate-400">
                    {point.latitude.toFixed(5)}, {point.longitude.toFixed(5)}
                    <span className="ml-2 text-slate-500">{point.altitude.toFixed(1)} m</span>
                  </div>
                  <ProvenanceBadge source={point.provenance} compact />
                </div>
              ))}
            </div>
          ) : (
            <EmptyState title="No telemetry linked" description="The persisted incident has no associated telemetry point." />
          )}
        </Card>
      </div>

      <Card className="mt-5 overflow-hidden">
        <PanelHeading
          title="Supporting frame records"
          detail={`${frames.length} text-only frame metadata record${frames.length === 1 ? "" : "s"} linked to the incident.`}
          action={<Video size={15} className="text-slate-500" />}
        />
        {frames.length ? (
          <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3 sm:p-5">
            {frames.map((frame) => (
              <article key={frame.id} className="rounded-xl border border-edge bg-black/10 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-mono text-[10px] text-cyan/85">{frame.id}</div>
                    <div className="mt-1 text-[9px] text-slate-500">{formatDate(frame.timestamp)} UTC</div>
                  </div>
                  <ProvenanceBadge source={frame.observation_provenance || frame.provenance} compact />
                </div>
                <p className="mt-3 text-[11px] leading-5 text-slate-300">{frame.description}</p>
                <div className="mt-3 flex items-start justify-between gap-3 border-t border-edge/70 pt-2.5 text-[9px] text-slate-500">
                  <span>{frame.object_types ? humanize(frame.object_types) : "No object observation"}</span>
                  <span className="text-right">{frame.telemetry_context || "Telemetry not associated"}</span>
                </div>
                <Link href={`/evidence?q=${encodeURIComponent(frame.id)}`} className="mt-3 inline-flex items-center gap-1 text-[9px] font-semibold text-cyan/80 hover:text-cyan">
                  Open in evidence explorer <ArrowUpRight size={11} />
                </Link>
              </article>
            ))}
          </div>
        ) : (
          <EmptyState title="No supporting frames linked" description="There are no frame records associated with this incident." />
        )}
      </Card>
    </div>
  );
}

function MetaItem({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <div className="rounded-xl border border-edge bg-black/10 px-3 py-2.5">
      <div className="flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-[0.12em] text-slate-500">{icon}{label}</div>
      <div className="mt-1.5 text-[10px] leading-4 text-slate-300">{value}</div>
    </div>
  );
}

function MiniValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-edge bg-black/10 px-3.5 py-2.5">
      <div className="text-[9px] font-bold uppercase tracking-[0.13em] text-slate-500">{label}</div>
      <div className="mt-1.5 truncate text-[11px] text-slate-300">{value}</div>
    </div>
  );
}
