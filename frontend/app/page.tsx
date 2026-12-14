"use client";

import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  BellRing,
  Camera,
  CarFront,
  ChevronRight,
  Clock3,
  Crosshair,
  MapPin,
  Radar,
  ShieldCheck,
  Waves,
} from "lucide-react";

import { Card, EmptyState, ErrorState, LoadingState, PanelHeading, ProvenanceBadge, SectionHeading, SeverityBadge, StatCard } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import { formatClock, formatDate, humanize } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";

export default function OverviewPage() {
  const { sessionData, loading: sessionLoading, error: sessionError, reload } = useSession();
  const sessionId = sessionData?.session.id;
  const report = useRemoteData(
    (signal) => (sessionId ? api.report(sessionId, signal) : Promise.reject(new Error("No simulated session is available."))),
    [sessionId],
  );

  if (sessionLoading && !sessionData) {
    return <LoadingState label="Connecting to the persisted simulated session" />;
  }
  if (!sessionData) {
    return (
      <div className="space-y-5">
        <SectionHeading eyebrow="Command overview" title="Operational picture" />
        {sessionError ? (
          <ErrorState message={sessionError} onRetry={reload} />
        ) : (
          <LoadingState label="Waiting for the FastAPI session" />
        )}
      </div>
    );
  }

  const { session, overview, alerts, frames } = sessionData;
  const recentAlerts = [...alerts].sort((a, b) => b.timestamp.localeCompare(a.timestamp)).slice(0, 5);
  const telemetryLinked = overview.frames - overview.frames_without_telemetry;
  const severityCounts = report.data?.alerts_by_severity ?? {};

  return (
    <div>
      <SectionHeading
        eyebrow="Command overview / persisted session"
        title="Operational picture"
        description="A concise readout of recorded events, rule-triggered alerts, and associated telemetry."
        action={
          <div className="flex items-center gap-2 rounded-xl border border-edge bg-panel px-3 py-2.5">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-cyan/40" />
              <span className="relative inline-flex size-2 rounded-full bg-cyan" />
            </span>
            <span className="text-[10px] font-bold uppercase tracking-[0.12em] text-slate-300">
              Persisted session
            </span>
          </div>
        }
      />

      <div className="mb-5 overflow-hidden rounded-2xl border border-cyan/15 bg-[linear-gradient(105deg,rgba(20,63,69,.42),rgba(15,27,38,.78)_45%,rgba(15,27,38,.55))]">
        <div className="flex flex-col gap-4 px-5 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="flex items-start gap-4">
            <div className="grid size-11 shrink-0 place-items-center rounded-2xl border border-cyan/20 bg-cyan/[0.08] text-cyan">
              <Radar size={21} strokeWidth={1.6} />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[15px] font-semibold tracking-tight text-slate-100">
                  {session.name}
                </h2>
                <ProvenanceBadge source={session.source_type} />
              </div>
              <p className="mt-1.5 text-[11px] leading-5 text-slate-400">
                Fixed authored scenario · Session <span className="font-mono text-slate-300">{session.id}</span>
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Clock3 size={13} className="text-cyan/80" />
              {formatDate(session.started_at)} UTC
            </span>
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck size={13} className="text-cyan/80" />
              {humanize(session.status)}
            </span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-cyan/10 bg-black/10 px-5 py-2.5 text-[9px] font-semibold uppercase tracking-[0.12em] text-amber/80 sm:px-6">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-amber" />
            Simulation only
          </span>
          <span>No live aircraft connection</span>
          <span>No real object detection</span>
          <span>Recorded text evidence only</span>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard label="Frames recorded" value={overview.frames} note="Persisted frame metadata" icon={<Camera size={17} />} accent="cyan" />
        <StatCard label="Observations" value={overview.observations} note="Scenario object records" icon={<Crosshair size={17} />} accent="blue" />
        <StatCard label="Incidents" value={overview.incidents} note={`${overview.active_incidents} currently open`} icon={<ShieldCheck size={17} />} accent="amber" />
        <StatCard label="Security alerts" value={overview.alerts} note="Emitted by existing rules" icon={<BellRing size={17} />} accent="rose" />
        <StatCard label="Vehicle entries" value={overview.vehicle_entries} note="Restricted-zone events" icon={<CarFront size={17} />} accent="cyan" />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.05fr_.95fr]">
        <Card className="overflow-hidden">
          <PanelHeading
            title="Alert severity profile"
            detail="Distribution of stored alerts by their rule-assigned severity."
            action={<span className="rounded-lg border border-edge px-2.5 py-1 text-[9px] font-semibold uppercase tracking-[0.1em] text-slate-500">This session</span>}
          />
          {report.loading ? (
            <div className="p-5"><LoadingState label="Loading report totals" /></div>
          ) : report.error ? (
            <div className="p-5 text-[12px] text-rose-200">{report.error}</div>
          ) : (
            <div className="p-4 sm:p-5">
              <div className="space-y-4">
                {["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"].map((severity) => {
                  const count = severityCounts[severity] ?? 0;
                  const max = Math.max(...Object.values(severityCounts), 1);
                  const width = Math.max((count / max) * 100, count > 0 ? 8 : 0);
                  const color = severity === "CRITICAL" ? "#fb7185" : severity === "HIGH" ? "#fb923c" : severity === "MEDIUM" ? "#eab96a" : severity === "LOW" ? "#7dd3fc" : "#94a3b8";
                  return (
                    <div className="grid grid-cols-[90px_1fr_28px] items-center gap-3" key={severity}>
                      <SeverityBadge severity={severity} />
                      <div className="h-2 overflow-hidden rounded-full bg-white/[0.045]">
                        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${width}%`, backgroundColor: color, boxShadow: count ? `0 0 12px ${color}45` : "none" }} />
                      </div>
                      <span className="text-right font-mono text-[11px] text-slate-300">{count}</span>
                    </div>
                  );
                })}
              </div>
              <div className="mt-6 flex items-center justify-between border-t border-edge pt-4 text-[10px] text-slate-500">
                <span>Totals are read from persisted alert records</span>
                <Link href="/report" className="inline-flex items-center gap-1 font-semibold text-cyan hover:text-cyan/80">
                  Full report <ArrowRight size={12} />
                </Link>
              </div>
            </div>
          )}
        </Card>

        <Card className="overflow-hidden">
          <PanelHeading
            title="Telemetry association"
            detail="Stored telemetry points linked to recorded frames."
            action={<MapPin size={16} className="text-cyan" />}
          />
          <div className="p-4 sm:p-5">
            <div className="flex items-end justify-between gap-4">
              <div>
                <div className="text-[32px] font-semibold tracking-[-0.05em] text-slate-100">
                  {telemetryLinked}<span className="ml-1 text-[15px] font-normal text-slate-500">/ {overview.frames}</span>
                </div>
                <div className="mt-1 text-[11px] text-muted">frames with associated telemetry</div>
              </div>
              <div className="rounded-xl border border-cyan/15 bg-cyan/[0.06] px-3 py-2 text-right">
                <div className="text-[15px] font-semibold text-cyan">
                  {overview.frames ? Math.round((telemetryLinked / overview.frames) * 100) : 0}%
                </div>
                <div className="mt-0.5 text-[8px] uppercase tracking-[0.15em] text-slate-500">Coverage</div>
              </div>
            </div>
            <div className="mt-4 h-2 overflow-hidden rounded-full bg-white/[0.045]">
              <div className="h-full rounded-full bg-gradient-to-r from-cyan/70 to-cyan transition-all" style={{ width: `${overview.frames ? (telemetryLinked / overview.frames) * 100 : 0}%` }} />
            </div>
            <div className="mt-5 rounded-xl border border-edge bg-black/10 p-3.5">
              <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-300">
                <WavesIcon />
                Latest recorded context
              </div>
              {frames.length > 0 ? (
                <div className="mt-2 flex items-start justify-between gap-3">
                  <p className="text-[11px] leading-5 text-slate-400">
                    {frames[frames.length - 1]?.telemetry_context || "No linked telemetry context"}
                  </p>
                  <span className="shrink-0 font-mono text-[9px] text-slate-500">
                    {formatClock(frames[frames.length - 1]?.timestamp)} UTC
                  </span>
                </div>
              ) : (
                <p className="mt-2 text-[11px] text-muted">No frame context is recorded.</p>
              )}
              <p className="mt-2 text-[9px] leading-4 text-amber/65">
                Persisted scenario data; this is not a live drone telemetry feed.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.15fr_.85fr]">
        <Card className="overflow-hidden">
          <PanelHeading
            title="Recent security activity"
            detail="Latest alerts generated by the persisted scenario."
            action={<Link href="/alerts" className="inline-flex items-center gap-1 text-[10px] font-semibold text-cyan hover:text-cyan/80">All alerts <ChevronRight size={13} /></Link>}
          />
          {recentAlerts.length ? (
            <div className="divide-y divide-edge/80">
              {recentAlerts.map((alert) => {
                const incidentId = alert.incident_ids?.split(",")[0]?.trim();
                return (
                  <div className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5" key={alert.id}>
                    <div className="flex min-w-0 items-start gap-3">
                      <div className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg border border-rose-300/10 bg-rose-300/[0.06] text-rose-200">
                        <BellRing size={14} />
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <SeverityBadge severity={alert.severity} />
                          <span className="font-mono text-[9px] text-slate-500">{alert.rule_id}</span>
                        </div>
                        <p className="mt-1.5 text-[12px] leading-5 text-slate-300">{alert.description}</p>
                        <p className="mt-1 text-[9px] text-slate-500">{formatDate(alert.timestamp)} UTC · {alert.location ?? "Location unavailable"}</p>
                      </div>
                    </div>
                    {incidentId ? (
                      <Link href={`/incidents/${encodeURIComponent(incidentId)}`} className="inline-flex shrink-0 items-center gap-1.5 self-start text-[10px] font-semibold text-cyan hover:text-cyan/80 sm:self-center">
                        Inspect <ArrowUpRight size={12} />
                      </Link>
                    ) : (
                      <span className="self-start text-[10px] text-slate-600 sm:self-center">No incident link</span>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState title="No alerts recorded" description="This simulated session has no persisted security alerts." />
          )}
        </Card>

        <Card className="overflow-hidden">
          <PanelHeading title="Session integrity" detail="Processing and evidence completeness." />
          <div className="space-y-3 p-4 sm:p-5">
            <IntegrityRow label="Scenario processing" value={session.status} good={session.status === "COMPLETE"} />
            <IntegrityRow label="Frame provenance" value={session.source_type} good={session.source_type === "SIMULATED"} />
            <IntegrityRow label="Telemetry association" value={`${telemetryLinked} / ${overview.frames} frames`} good={overview.frames_without_telemetry === 0} />
            <IntegrityRow label="Unacknowledged alerts" value={String(alerts.filter((alert) => !alert.acknowledged).length)} good={alerts.every((alert) => alert.acknowledged)} />
            <Link href="/report" className="mt-2 flex items-center justify-between rounded-xl border border-edge bg-black/10 px-3.5 py-3 text-[11px] text-slate-300 transition hover:border-cyan/20 hover:text-cyan">
              View session completeness report
              <ArrowRight size={14} />
            </Link>
          </div>
        </Card>
      </div>
    </div>
  );
}

function IntegrityRow({ label, value, good }: { label: string; value: string; good: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-edge/70 pb-3 last:border-0 last:pb-0">
      <span className="text-[11px] text-muted">{label}</span>
      <span className={`inline-flex items-center gap-1.5 text-right text-[10px] font-semibold ${good ? "text-cyan" : "text-amber"}`}>
        <span className={`size-1.5 rounded-full ${good ? "bg-cyan" : "bg-amber"}`} />
        {humanize(value)}
      </span>
    </div>
  );
}

function WavesIcon() {
  return <Waves size={14} className="text-cyan" />;
}
