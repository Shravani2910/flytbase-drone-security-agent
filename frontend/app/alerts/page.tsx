"use client";

import Link from "next/link";
import { AlertTriangle, BellRing, Check, ChevronLeft, ChevronRight, LoaderCircle, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { SessionUnavailable } from "@/components/session-unavailable";
import { Card, EmptyState, ErrorState, FilterSelect, LoadingState, PanelHeading, ProvenanceBadge, SectionHeading, SeverityBadge } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";

const pageSize = 10;

export default function SecurityAlertsPage() {
  const { sessionData } = useSession();
  const sessionId = sessionData?.session.id;
  const [severity, setSeverity] = useState("");
  const [acknowledgement, setAcknowledgement] = useState("");
  const [offset, setOffset] = useState(0);
  const [pendingAlertId, setPendingAlertId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const alerts = useRemoteData(
    (signal) =>
      sessionId
        ? api.alerts(
            sessionId,
            {
              severity: severity || undefined,
              acknowledged: acknowledgement === "" ? undefined : acknowledgement === "acknowledged",
              limit: pageSize,
              offset,
            },
            signal,
          )
        : Promise.reject(new Error("No simulated session is available.")),
    [sessionId, severity, acknowledgement, offset],
  );

  async function acknowledge(alertId: string) {
    if (!sessionId) return;
    setPendingAlertId(alertId);
    setActionError(null);
    try {
      await api.acknowledgeAlert(sessionId, alertId);
      alerts.reload();
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "The alert could not be acknowledged.");
    } finally {
      setPendingAlertId(null);
    }
  }

  if (!sessionId) return <SessionUnavailable />;
  const alertPage = alerts.data;

  return (
    <div>
      <SectionHeading
        eyebrow="Rule output / operator review"
        title="Security alerts"
        description="Review persisted rule-triggered alerts, inspect linked evidence, and record acknowledgement."
        action={sessionData && <ProvenanceBadge source={sessionData.source_type} />}
      />

      <Card className="mb-5 overflow-hidden">
        <PanelHeading title="Alert filters" detail="Filter by severity and acknowledgement state." action={<BellRing size={15} className="text-cyan" />} />
        <div className="grid gap-3 p-4 sm:grid-cols-2 sm:p-5">
          <FilterSelect
            label="Severity"
            value={severity}
            onChange={(value) => { setSeverity(value); setOffset(0); }}
            options={[
              { label: "All severities", value: "" },
              ...["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"].map((value) => ({ label: value, value })),
            ]}
          />
          <FilterSelect
            label="Acknowledgement"
            value={acknowledgement}
            onChange={(value) => { setAcknowledgement(value); setOffset(0); }}
            options={[
              { label: "All states", value: "" },
              { label: "Unacknowledged", value: "unacknowledged" },
              { label: "Acknowledged", value: "acknowledged" },
            ]}
          />
        </div>
      </Card>

      {actionError && (
        <div role="alert" className="mb-4 flex items-start gap-2 rounded-xl border border-danger/20 bg-danger/[0.05] p-3 text-[11px] leading-5 text-rose-200">
          <AlertTriangle size={14} className="mt-0.5 shrink-0 text-danger" />
          {actionError}
        </div>
      )}

      <Card className="overflow-hidden">
        <PanelHeading
          title="Alert ledger"
          detail={alertPage ? `${alertPage.total} matching alert${alertPage.total === 1 ? "" : "s"} · ${alertPage.source_type} source` : "Stored alerts, rule IDs, and evidence references"}
          action={<ShieldCheck size={15} className="text-slate-500" />}
        />
        {alerts.loading ? (
          <div className="p-4"><LoadingState label="Loading persisted alerts" /></div>
        ) : alerts.error ? (
          <div className="p-4"><ErrorState message={alerts.error} onRetry={alerts.reload} /></div>
        ) : alertPage?.items.length ? (
          <>
            <div className="divide-y divide-edge/80">
              {alertPage.items.map((alert) => {
                const incidentId = alert.incident_ids?.split(",")[0]?.trim();
                const pending = pendingAlertId === alert.id;
                return (
                  <article key={alert.id} className="px-4 py-4 sm:px-5 sm:py-5">
                    <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                      <div className="flex min-w-0 items-start gap-3">
                        <div className={`mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl border ${alert.severity === "CRITICAL" || alert.severity === "HIGH" ? "border-rose-300/15 bg-rose-300/[0.06] text-rose-200" : "border-amber/15 bg-amber/[0.06] text-amber"}`}>
                          <BellRing size={16} />
                        </div>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <SeverityBadge severity={alert.severity} />
                            <ProvenanceBadge source={alertPage.source_type} compact />
                            <span className="font-mono text-[9px] text-slate-500">{alert.rule_id}</span>
                          </div>
                          <p className="mt-2 text-[13px] font-medium leading-5 text-slate-200">{alert.description}</p>
                          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[9px] text-slate-500">
                            <span>{formatDate(alert.timestamp)} UTC</span>
                            <span>{alert.location || "Location unavailable"}</span>
                            <span className="font-mono">Alert {alert.id}</span>
                          </div>
                          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[9px] text-slate-500">
                            <span>Incidents: {alert.incident_ids || "None linked"}</span>
                            <span>Evidence frames: {alert.evidence_frame_ids || "None linked"}</span>
                          </div>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2 pl-12 lg:pl-0">
                        {incidentId && (
                          <Link href={`/incidents/${encodeURIComponent(incidentId)}`} className="rounded-xl border border-edge px-3 py-2 text-[10px] font-semibold text-slate-300 transition hover:border-cyan/25 hover:text-cyan">
                            Inspect evidence
                          </Link>
                        )}
                        {alert.acknowledged ? (
                          <span className="inline-flex items-center gap-1.5 rounded-xl border border-cyan/15 bg-cyan/[0.06] px-3 py-2 text-[10px] font-semibold text-cyan">
                            <Check size={13} /> Acknowledged
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => acknowledge(alert.id)}
                            disabled={pending}
                            className="inline-flex items-center gap-1.5 rounded-xl border border-amber/20 bg-amber/[0.06] px-3 py-2 text-[10px] font-semibold text-amber transition hover:bg-amber/10 disabled:cursor-wait disabled:opacity-50"
                          >
                            {pending ? <LoaderCircle size={13} className="animate-spin" /> : <Check size={13} />}
                            {pending ? "Saving…" : "Acknowledge"}
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
            <div className="flex items-center justify-between border-t border-edge px-4 py-3 sm:px-5">
              <span className="text-[10px] text-muted">
                {alertPage.offset + 1}–{Math.min(alertPage.offset + alertPage.items.length, alertPage.total)} of {alertPage.total}
              </span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))} aria-label="Previous alerts page" className="grid size-8 place-items-center rounded-lg border border-edge text-slate-400 hover:text-cyan disabled:opacity-30"><ChevronLeft size={15} /></button>
                <button type="button" disabled={offset + pageSize >= alertPage.total} onClick={() => setOffset(offset + pageSize)} aria-label="Next alerts page" className="grid size-8 place-items-center rounded-lg border border-edge text-slate-400 hover:text-cyan disabled:opacity-30"><ChevronRight size={15} /></button>
              </div>
            </div>
          </>
        ) : (
          <EmptyState title="No alerts match these filters" description="There may be no alerts in this session or the current filters exclude them." />
        )}
      </Card>
    </div>
  );
}
