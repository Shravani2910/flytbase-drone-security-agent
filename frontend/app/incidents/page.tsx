"use client";

import Link from "next/link";
import { ArrowRight, CalendarClock, ChevronLeft, ChevronRight, Filter } from "lucide-react";
import { useState } from "react";

import { SessionUnavailable } from "@/components/session-unavailable";
import { Card, EmptyState, ErrorState, FilterSelect, LoadingState, PanelHeading, ProvenanceBadge, SectionHeading, SeverityBadge } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import { formatDate, humanize } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";

const pageSize = 10;

export default function IncidentTimelinePage() {
  const { sessionData } = useSession();
  const sessionId = sessionData?.session.id;
  const [objectType, setObjectType] = useState("");
  const [severity, setSeverity] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [offset, setOffset] = useState(0);

  const timeline = useRemoteData(
    (signal) =>
      sessionId
        ? api.incidents(
            sessionId,
            {
              object_type: objectType || undefined,
              severity: severity || undefined,
              start: start ? new Date(start).toISOString() : undefined,
              end: end ? new Date(end).toISOString() : undefined,
              limit: pageSize,
              offset,
            },
            signal,
          )
        : Promise.reject(new Error("No simulated session is available.")),
    [sessionId, objectType, severity, start, end, offset],
  );

  if (!sessionId) {
    return <SessionUnavailable />;
  }
  const incidentPage = timeline.data;

  return (
    <div>
      <SectionHeading
        eyebrow="Event review / session evidence"
        title="Incident timeline"
        description="Filter persisted incidents by object type, rule severity, and UTC observation window."
        action={sessionData && <ProvenanceBadge source={sessionData.source_type} />}
      />

      <Card className="mb-5 overflow-hidden">
        <PanelHeading
          title="Timeline filters"
          detail="Filters are sent to the FastAPI session endpoint."
          action={<Filter size={15} className="text-cyan" />}
        />
        <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-5">
          <FilterSelect
            label="Object type"
            value={objectType}
            onChange={(value) => { setObjectType(value); setOffset(0); }}
            options={[
              { label: "All objects", value: "" },
              { label: "Person", value: "person" },
              { label: "Vehicle", value: "vehicle" },
            ]}
          />
          <FilterSelect
            label="Severity"
            value={severity}
            onChange={(value) => { setSeverity(value); setOffset(0); }}
            options={[
              { label: "All severities", value: "" },
              ...["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"].map((value) => ({ label: humanize(value), value })),
            ]}
          />
          <label className="block">
            <span className="mb-1.5 block text-[9px] font-bold uppercase tracking-[0.14em] text-muted">From (local time)</span>
            <input type="datetime-local" value={start} onChange={(event) => { setStart(event.target.value); setOffset(0); }} className="h-10 w-full rounded-xl border border-edge bg-[#0b1722] px-3 text-[11px] text-slate-200 outline-none focus:border-cyan/40" />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-[9px] font-bold uppercase tracking-[0.14em] text-muted">To (local time)</span>
            <input type="datetime-local" value={end} onChange={(event) => { setEnd(event.target.value); setOffset(0); }} className="h-10 w-full rounded-xl border border-edge bg-[#0b1722] px-3 text-[11px] text-slate-200 outline-none focus:border-cyan/40" />
          </label>
          <div className="flex items-end">
            <button type="button" onClick={() => { setObjectType(""); setSeverity(""); setStart(""); setEnd(""); setOffset(0); }} className="h-10 w-full rounded-xl border border-edge px-3 text-[11px] font-semibold text-slate-400 transition hover:border-slate-500/40 hover:text-slate-200">
              Clear filters
            </button>
          </div>
        </div>
      </Card>

      <Card className="overflow-hidden">
        <PanelHeading
          title="Recorded incidents"
          detail={incidentPage ? `${incidentPage.total} matching incident${incidentPage.total === 1 ? "" : "s"} · sorted by event timestamp` : "Persisted event records and related evidence"}
          action={
            <span className="inline-flex items-center gap-1.5 rounded-full border border-edge px-2.5 py-1 text-[9px] text-slate-500">
              <CalendarClock size={12} /> UTC timestamps
            </span>
          }
        />
        {timeline.loading ? (
          <div className="p-4"><LoadingState /></div>
        ) : timeline.error ? (
          <div className="p-4"><ErrorState message={timeline.error} onRetry={timeline.reload} /></div>
        ) : incidentPage?.items.length ? (
          <>
            <div className="divide-y divide-edge/80">
              {incidentPage.items.map((incident, index) => (
                <article key={incident.id} className="relative grid gap-4 px-4 py-5 sm:grid-cols-[44px_1fr_auto] sm:px-5">
                  <div className="hidden flex-col items-center sm:flex">
                    <div className={`grid size-8 place-items-center rounded-full border text-[10px] font-bold ${incident.severity === "HIGH" || incident.severity === "CRITICAL" ? "border-rose-300/20 bg-rose-300/[0.06] text-rose-200" : "border-cyan/20 bg-cyan/[0.06] text-cyan"}`}>
                      {String(offset + index + 1).padStart(2, "0")}
                    </div>
                    {index < incidentPage.items.length - 1 && <div className="mt-2 w-px flex-1 bg-edge" />}
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <SeverityBadge severity={incident.severity} />
                      <ProvenanceBadge source={sessionData?.source_type ?? "SIMULATED"} compact />
                      <span className="font-mono text-[9px] text-slate-500">{incident.id}</span>
                    </div>
                    <h2 className="mt-2 text-[14px] font-semibold text-slate-200">
                      {humanize(incident.object_type)} · {incident.triggering_location ?? incident.location ?? "Location unavailable"}
                    </h2>
                    <p className="mt-1.5 max-w-3xl text-[12px] leading-5 text-slate-400">{incident.description}</p>
                    <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-[10px] text-slate-500">
                      <span>{formatDate(incident.timestamp)} UTC</span>
                      <span>{incident.detection_count} observation{incident.detection_count === 1 ? "" : "s"}</span>
                      <span>Rule: {incident.rule_ids || "No alert rule matched"}</span>
                      <span>Evidence: {incident.evidence_frame_ids || "None linked"}</span>
                    </div>
                  </div>
                  <Link href={`/incidents/${encodeURIComponent(incident.id)}`} className="inline-flex items-center justify-center gap-1.5 self-start rounded-xl border border-edge px-3 py-2 text-[10px] font-semibold text-slate-300 transition hover:border-cyan/25 hover:text-cyan sm:self-center">
                    Inspect <ArrowRight size={13} />
                  </Link>
                </article>
              ))}
            </div>
            <div className="flex items-center justify-between border-t border-edge px-4 py-3 sm:px-5">
              <span className="text-[10px] text-muted">
                {incidentPage.offset + 1}–{Math.min(incidentPage.offset + incidentPage.items.length, incidentPage.total)} of {incidentPage.total}
              </span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))} className="grid size-8 place-items-center rounded-lg border border-edge text-slate-400 hover:text-cyan disabled:opacity-30"><ChevronLeft size={15} /></button>
                <button type="button" disabled={offset + pageSize >= incidentPage.total} onClick={() => setOffset(offset + pageSize)} className="grid size-8 place-items-center rounded-lg border border-edge text-slate-400 hover:text-cyan disabled:opacity-30"><ChevronRight size={15} /></button>
              </div>
            </div>
          </>
        ) : (
          <EmptyState title="No incidents match these filters" description="Adjust the timeline filters or clear them to see all persisted incidents for this session." />
        )}
      </Card>
    </div>
  );
}
