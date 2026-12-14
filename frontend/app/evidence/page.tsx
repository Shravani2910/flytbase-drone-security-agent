"use client";

import Link from "next/link";
import { ChevronLeft, ChevronRight, FileSearch, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { SessionUnavailable } from "@/components/session-unavailable";
import { Card, EmptyState, ErrorState, FilterSelect, LoadingState, PanelHeading, ProvenanceBadge, ProvenanceNotice, SectionHeading } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import { formatDate, humanize } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";

const pageSize = 12;

export default function EvidenceExplorerPage() {
  const { sessionData } = useSession();
  const sessionId = sessionData?.session.id;
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [provenance, setProvenance] = useState("");
  const [objectType, setObjectType] = useState("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initialQuery = params.get("q");
    if (initialQuery) {
      setQuery(initialQuery);
      setSubmittedQuery(initialQuery);
    }
  }, []);

  const frames = useRemoteData(
    (signal) =>
      sessionId
        ? api.frames(
            sessionId,
            {
              q: submittedQuery || undefined,
              provenance: provenance || undefined,
              object_type: objectType || undefined,
              limit: pageSize,
              offset,
            },
            signal,
          )
        : Promise.reject(new Error("No simulated session is available.")),
    [sessionId, submittedQuery, provenance, objectType, offset],
  );

  if (!sessionId) return <SessionUnavailable />;

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOffset(0);
    setSubmittedQuery(query.trim());
  }

  return (
    <div>
      <SectionHeading
        eyebrow="Evidence indexing / provenance retained"
        title="Evidence explorer"
        description="Search persisted frame descriptions and inspect linked objects, telemetry context, and incident references."
        action={sessionData && <ProvenanceBadge source={sessionData.source_type} />}
      />
      <ProvenanceNotice text="The current session stores frame descriptions and metadata, not video imagery. All records shown here are authored simulated evidence." />

      <Card className="mt-5 overflow-hidden">
        <PanelHeading title="Search indexed records" detail="Search terms and filters are sent to the existing session evidence endpoint." action={<SlidersHorizontal size={15} className="text-cyan" />} />
        <div className="grid gap-4 p-4 lg:grid-cols-[minmax(240px,1fr)_180px_180px] lg:items-end sm:p-5">
          <form onSubmit={submitSearch}>
            <label htmlFor="evidence-search" className="mb-1.5 block text-[9px] font-bold uppercase tracking-[0.14em] text-muted">Search term</label>
            <div className="flex h-10 overflow-hidden rounded-xl border border-edge bg-[#0b1722] transition focus-within:border-cyan/40 focus-within:ring-2 focus-within:ring-cyan/10">
              <Search size={15} className="my-auto ml-3 shrink-0 text-slate-500" />
              <input id="evidence-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Frame ID, object type, timestamp, incident…" className="min-w-0 flex-1 bg-transparent px-2.5 text-[11px] text-slate-200 outline-none placeholder:text-slate-600" />
              <button type="submit" className="m-1 rounded-lg bg-cyan/10 px-3 text-[10px] font-bold text-cyan transition hover:bg-cyan/15">Search</button>
            </div>
          </form>
          <FilterSelect
            label="Provenance"
            value={provenance}
            onChange={(value) => { setProvenance(value); setOffset(0); }}
            options={[
              { label: "All sources", value: "" },
              { label: "Simulated", value: "SIMULATED" },
              { label: "Real detection", value: "REAL_DETECTION" },
            ]}
          />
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
        </div>
      </Card>

      <Card className="mt-5 overflow-hidden">
        <PanelHeading
          title="Frame records"
          detail={frames.data ? `${frames.data.total} matching record${frames.data.total === 1 ? "" : "s"} · ${frames.data.source_type} provenance` : "Stored frame metadata and linked context"}
          action={<FileSearch size={15} className="text-slate-500" />}
        />
        {frames.loading ? (
          <div className="p-4"><LoadingState label="Searching stored evidence" /></div>
        ) : frames.error ? (
          <div className="p-4"><ErrorState message={frames.error} onRetry={frames.reload} /></div>
        ) : frames.data?.items.length ? (
          <>
            <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3 sm:p-5">
              {frames.data.items.map((frame) => {
                const incidentId = frame.incident_ids?.split(",")[0]?.trim();
                return (
                  <article key={frame.id} className="group rounded-2xl border border-edge bg-[#0a1620]/65 p-4 transition hover:border-cyan/20 hover:bg-[#0d1b27]">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="truncate font-mono text-[10px] text-cyan/85">{frame.id}</div>
                        <div className="mt-1 text-[9px] text-slate-500">{formatDate(frame.timestamp)} UTC</div>
                      </div>
                      <ProvenanceBadge source={frame.observation_provenance || frame.provenance} compact />
                    </div>
                    <div className="mt-4 flex min-h-8 flex-wrap items-center gap-1.5">
                      {(frame.object_types || "").split(", ").filter(Boolean).map((type) => (
                        <span className="rounded-md border border-edge bg-white/[0.025] px-2 py-1 text-[9px] text-slate-400" key={type}>{humanize(type)}</span>
                      ))}
                      {!frame.object_types && <span className="text-[9px] text-slate-600">No object observation</span>}
                    </div>
                    <p className="mt-3 min-h-[44px] text-[11px] leading-5 text-slate-300">{frame.description}</p>
                    <div className="mt-3 rounded-xl border border-edge/70 bg-black/10 px-3 py-2.5">
                      <div className="text-[8px] font-bold uppercase tracking-[0.13em] text-slate-600">Telemetry context</div>
                      <div className="mt-1 text-[10px] leading-4 text-slate-400">{frame.telemetry_context || "No telemetry associated"}</div>
                    </div>
                    <div className="mt-3 flex items-center justify-between border-t border-edge/70 pt-3">
                      <span className="font-mono text-[8px] text-slate-600">{frame.incident_ids ? "Linked incident" : "No incident link"}</span>
                      {incidentId ? (
                        <Link href={`/incidents/${encodeURIComponent(incidentId)}`} className="text-[9px] font-semibold text-cyan/80 transition hover:text-cyan">Inspect incident →</Link>
                      ) : (
                        <span className="text-[9px] text-slate-600">No linked incident</span>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
            <div className="flex items-center justify-between border-t border-edge px-4 py-3 sm:px-5">
              <span className="text-[10px] text-muted">
                {frames.data.offset + 1}–{Math.min(frames.data.offset + frames.data.items.length, frames.data.total)} of {frames.data.total}
              </span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))} aria-label="Previous evidence page" className="grid size-8 place-items-center rounded-lg border border-edge text-slate-400 hover:text-cyan disabled:opacity-30"><ChevronLeft size={15} /></button>
                <button type="button" disabled={offset + pageSize >= frames.data.total} onClick={() => setOffset(offset + pageSize)} aria-label="Next evidence page" className="grid size-8 place-items-center rounded-lg border border-edge text-slate-400 hover:text-cyan disabled:opacity-30"><ChevronRight size={15} /></button>
              </div>
            </div>
          </>
        ) : (
          <EmptyState title="No frame records found" description="Try a different search term or adjust the evidence filters." />
        )}
      </Card>
    </div>
  );
}
