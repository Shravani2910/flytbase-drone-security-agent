"use client";

import Link from "next/link";
import {
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  ClipboardList,
  FileWarning,
  Gauge,
  ShieldAlert,
  Video,
} from "lucide-react";

import { SessionUnavailable } from "@/components/session-unavailable";
import { Card, EmptyState, ErrorState, LoadingState, PanelHeading, ProvenanceBadge, SectionHeading, SeverityBadge, StatCard } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import { formatDate, humanize } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";

const severityOrder = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"];

export default function SessionReportPage() {
  const { sessionData } = useSession();
  const sessionId = sessionData?.session.id;
  const report = useRemoteData(
    (signal) => (sessionId ? api.report(sessionId, signal) : Promise.reject(new Error("No simulated session is available."))),
    [sessionId],
  );
  const reportData = report.data;

  if (!sessionId) return <SessionUnavailable />;

  return (
    <div>
      <SectionHeading
        eyebrow="Session review / reproducible summary"
        title="Session report"
        description="A reproducible summary assembled from persisted session, incident, alert, and evidence records."
        action={sessionData && <ProvenanceBadge source={sessionData.source_type} />}
      />

      {report.loading ? (
        <LoadingState label="Assembling report from stored records" />
      ) : report.error ? (
        <ErrorState message={report.error} onRetry={report.reload} />
      ) : reportData ? (
        <>
          <div className="mb-5 flex flex-col gap-3 rounded-2xl border border-amber/15 bg-amber/[0.04] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-2.5">
              <FileWarning size={16} className="mt-0.5 shrink-0 text-amber" />
              <p className="text-[11px] leading-5 text-amber/80">
                Simulated session report. This data does not represent live monitoring, real detections, or operational flight telemetry.
              </p>
            </div>
            <ProvenanceBadge source={reportData.source_type} />
          </div>

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard label="Frames processed" value={reportData.frames_processed} note="Persisted frame records" icon={<Video size={17} />} accent="cyan" />
            <StatCard label="Object observations" value={reportData.object_observations} note="Stored scenario observations" icon={<Gauge size={17} />} accent="blue" />
            <StatCard label="Distinct incidents" value={reportData.distinct_incidents} note="Incident records in this session" icon={<ShieldAlert size={17} />} accent="amber" />
            <StatCard label="Vehicle intrusions" value={reportData.vehicle_intrusions} note="Restricted-area alert records" icon={<BarChart3 size={17} />} accent="rose" />
          </div>

          <div className="mt-5 grid gap-5 xl:grid-cols-[.8fr_1.2fr]">
            <Card className="overflow-hidden">
              <PanelHeading title="Alerts by severity" detail="Counts as returned by the session report endpoint." action={<BarChart3 size={15} className="text-cyan" />} />
              <div className="space-y-4 p-4 sm:p-5">
                {severityOrder.map((severity) => {
                  const count = reportData.alerts_by_severity[severity] ?? 0;
                  const max = Math.max(...Object.values(reportData.alerts_by_severity), 1);
                  const width = Math.max((count / max) * 100, count > 0 ? 8 : 0);
                  const color = severity === "CRITICAL" ? "#fb7185" : severity === "HIGH" ? "#fb923c" : severity === "MEDIUM" ? "#eab96a" : severity === "LOW" ? "#7dd3fc" : "#94a3b8";
                  return (
                    <div className="grid grid-cols-[90px_1fr_28px] items-center gap-3" key={severity}>
                      <SeverityBadge severity={severity} />
                      <div className="h-2 overflow-hidden rounded-full bg-white/[0.045]">
                        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${width}%`, backgroundColor: color }} />
                      </div>
                      <span className="text-right font-mono text-[11px] text-slate-300">{count}</span>
                    </div>
                  );
                })}
                <div className="border-t border-edge pt-3 text-[9px] leading-4 text-slate-600">
                  Alert severities reflect the existing deterministic security rules.
                </div>
              </div>
            </Card>

            <Card className="overflow-hidden">
              <PanelHeading title="Important event timeline" detail={`${reportData.important_events.length} incident record${reportData.important_events.length === 1 ? "" : "s"} included in the report.`} action={<ClipboardList size={15} className="text-cyan" />} />
              {reportData.important_events.length ? (
                <div className="divide-y divide-edge/80">
                  {reportData.important_events.map((event) => (
                    <Link key={event.incident_id} href={`/incidents/${encodeURIComponent(event.incident_id)}`} className="group grid gap-3 px-4 py-4 transition hover:bg-white/[0.015] sm:grid-cols-[1fr_auto] sm:items-center sm:px-5">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <SeverityBadge severity={event.severity} />
                          <ProvenanceBadge source={reportData.source_type} compact />
                        </div>
                        <div className="mt-2 text-[12px] font-medium text-slate-300">{humanize(event.object_type)} · {event.location || "Location unavailable"}</div>
                        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[9px] text-slate-500">
                          <span>{formatDate(event.timestamp)} UTC</span>
                          <span>Evidence: {event.evidence_frame_ids || "None linked"}</span>
                        </div>
                      </div>
                      <span className="inline-flex items-center gap-1 text-[9px] font-semibold text-slate-500 transition group-hover:text-cyan">
                        Incident detail <ArrowUpRight size={12} />
                      </span>
                    </Link>
                  ))}
                </div>
              ) : (
                <EmptyState title="No important events" description="No incident records were included in this session summary." />
              )}
            </Card>
          </div>

          <Card className="mt-5 overflow-hidden">
            <PanelHeading title="Data completeness" detail="Processing status and evidence association notes returned by the report service." action={<CheckCircle2 size={15} className="text-cyan" />} />
            <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3 sm:p-5">
              {reportData.missing_data.map((item, index) => {
                const complete = item.toLowerCase().includes("no incomplete processing");
                return (
                  <div key={`${index}-${item}`} className={`flex items-start gap-2.5 rounded-xl border p-3.5 ${complete ? "border-cyan/15 bg-cyan/[0.035]" : "border-amber/15 bg-amber/[0.035]"}`}>
                    {complete ? <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-cyan" /> : <FileWarning size={14} className="mt-0.5 shrink-0 text-amber" />}
                    <span className={`text-[10px] leading-5 ${complete ? "text-cyan/75" : "text-amber/75"}`}>{item}</span>
                  </div>
                );
              })}
            </div>
          </Card>

          <Card className="mt-5 overflow-hidden">
            <PanelHeading title="Report metadata" detail="Session identity and source provenance." />
            <div className="grid gap-3 p-4 sm:grid-cols-3 sm:p-5">
              <Metadata label="Session ID" value={reportData.session_id} />
              <Metadata label="Evidence source" value={reportData.source_type} />
              <Metadata label="Alerts included" value={String(reportData.alerts.length)} />
            </div>
          </Card>
        </>
      ) : (
        <EmptyState title="Report unavailable" description="The report endpoint returned no session summary." />
      )}
    </div>
  );
}

function Metadata({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-edge bg-black/10 px-3.5 py-3">
      <div className="text-[9px] font-bold uppercase tracking-[0.13em] text-slate-500">{label}</div>
      <div className="mt-1.5 break-all font-mono text-[10px] text-slate-300">{value}</div>
    </div>
  );
}
