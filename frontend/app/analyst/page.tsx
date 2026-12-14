"use client";

import { ArrowRight, BookOpenCheck, CircleHelp, LoaderCircle, Search, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";

import { SessionUnavailable } from "@/components/session-unavailable";
import { Card, EmptyState, ErrorState, PanelHeading, ProvenanceBadge, SectionHeading } from "@/components/ui";
import { useSession } from "@/components/session-provider";
import { api } from "@/lib/api";
import type { AnalystQueryResponse } from "@/lib/types";

const suggestions = [
  "How many distinct vehicle intrusion incidents occurred?",
  "Which vehicles were observed?",
  "What happened near the main gate?",
  "Which security alerts were generated?",
  "What was the highest severity incident?",
  "Show events between 2026-12-13T10:00:00Z and 2026-12-13T10:05:00Z",
];

export default function AnalystPage() {
  const { sessionData } = useSession();
  const sessionId = sessionData?.session.id;
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AnalystQueryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(value: string) {
    if (!sessionId || !value.trim() || loading) return;
    setQuestion(value);
    setLoading(true);
    setError(null);
    setAnswer(null);
    try {
      const result = await api.askAnalyst(sessionId, value.trim());
      setAnswer(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The analyst query could not be completed.");
    } finally {
      setLoading(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void ask(question);
  }

  if (!sessionId) return <SessionUnavailable />;

  return (
    <div>
      <SectionHeading
        eyebrow="Deterministic evidence analyst"
        title="Ask the analyst"
        description="Query supported intents against persisted session records. Unsupported questions are not guessed or completed with generated facts."
        action={sessionData && <ProvenanceBadge source={sessionData.source_type} />}
      />

      <div className="grid gap-5 xl:grid-cols-[.8fr_1.2fr]">
        <Card className="h-fit overflow-hidden">
          <PanelHeading title="Query stored records" detail="Questions are evaluated by the existing deterministic analyst service." action={<BookOpenCheck size={15} className="text-cyan" />} />
          <div className="p-4 sm:p-5">
            <form onSubmit={submit}>
              <label htmlFor="analyst-question" className="mb-2 block text-[9px] font-bold uppercase tracking-[0.14em] text-muted">Your question</label>
              <textarea
                id="analyst-question"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                maxLength={1000}
                rows={4}
                placeholder="Ask about vehicle entries, observed tracks, alerts, gate activity, or a time range…"
                className="w-full resize-y rounded-xl border border-edge bg-[#0b1722] p-3 text-[12px] leading-5 text-slate-200 outline-none transition placeholder:text-slate-600 focus:border-cyan/40 focus:ring-2 focus:ring-cyan/10"
              />
              <div className="mt-2 flex items-center justify-between text-[9px] text-slate-600">
                <span>Maximum 1,000 characters</span>
                <span>{question.length} / 1,000</span>
              </div>
              <button
                type="submit"
                disabled={!question.trim() || loading}
                className="mt-4 inline-flex h-10 w-full items-center justify-center gap-2 rounded-xl border border-cyan/20 bg-cyan/[0.09] text-[11px] font-bold text-cyan transition hover:bg-cyan/[0.14] disabled:cursor-not-allowed disabled:opacity-40"
              >
                {loading ? <LoaderCircle size={14} className="animate-spin" /> : <Search size={14} />}
                {loading ? "Searching persisted evidence…" : "Search stored evidence"}
                {!loading && <ArrowRight size={13} />}
              </button>
            </form>

            <div className="mt-6 border-t border-edge pt-4">
              <div className="mb-3 flex items-center gap-2 text-[9px] font-bold uppercase tracking-[0.15em] text-slate-500">
                <Sparkles size={12} className="text-amber" /> Suggested questions
              </div>
              <div className="space-y-2">
                {suggestions.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    disabled={loading}
                    onClick={() => void ask(suggestion)}
                    className="group flex w-full items-start justify-between gap-3 rounded-xl border border-edge bg-black/10 px-3 py-2.5 text-left text-[10px] leading-4 text-slate-400 transition hover:border-cyan/20 hover:bg-cyan/[0.035] hover:text-slate-200 disabled:opacity-50"
                  >
                    {suggestion}
                    <ArrowRight size={12} className="mt-0.5 shrink-0 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-cyan" />
                  </button>
                ))}
              </div>
            </div>
          </div>
        </Card>

        <Card className="min-h-[420px] overflow-hidden">
          <PanelHeading title="Analyst response" detail="Response and records returned by the FastAPI analyst endpoint." action={answer && <ProvenanceBadge source={answer.source_type} compact />} />
          {loading ? (
            <div className="flex min-h-[360px] flex-col items-center justify-center">
              <LoaderCircle size={25} className="animate-spin text-cyan" />
              <p className="mt-3 text-[12px] font-medium text-slate-300">Searching persisted records</p>
              <p className="mt-1 text-[10px] text-muted">The analyst does not infer outside stored evidence.</p>
            </div>
          ) : error ? (
            <div className="p-4"><ErrorState message={error} /></div>
          ) : answer ? (
            <div className="p-4 sm:p-5">
              <div className={`rounded-2xl border p-4 ${answer.supported ? "border-cyan/15 bg-cyan/[0.045]" : "border-amber/15 bg-amber/[0.045]"}`}>
                <div className="flex items-center gap-2">
                  {answer.supported ? <BookOpenCheck size={15} className="text-cyan" /> : <CircleHelp size={15} className="text-amber" />}
                  <span className={`text-[9px] font-bold uppercase tracking-[0.14em] ${answer.supported ? "text-cyan" : "text-amber"}`}>
                    {answer.supported ? "Supported intent" : "Unsupported question"}
                  </span>
                  {answer.intent && <span className="rounded-md border border-edge px-2 py-0.5 font-mono text-[8px] text-slate-500">{answer.intent}</span>}
                </div>
                <p className="mt-3 text-[14px] leading-6 text-slate-200">{answer.answer}</p>
                <p className="mt-2 text-[9px] text-slate-500">Source session: {answer.session_id} · {answer.source_type}</p>
              </div>
              <div className="mt-5">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-[11px] font-semibold text-slate-300">Supporting records</h3>
                  <span className="font-mono text-[9px] text-slate-500">{answer.records.length} record{answer.records.length === 1 ? "" : "s"}</span>
                </div>
                {answer.records.length ? (
                  <div className="scrollbar-thin max-h-[460px] space-y-3 overflow-auto">
                    {answer.records.map((record, index) => (
                      <div className="rounded-xl border border-edge bg-black/10 p-3.5" key={`${String(record.id ?? record.incident_id ?? record.alert_id ?? index)}-${index}`}>
                        <div className="mb-2 flex items-center justify-between gap-2">
                          <span className="text-[9px] font-bold uppercase tracking-[0.12em] text-slate-500">Record {String(index + 1).padStart(2, "0")}</span>
                          <span className="max-w-[70%] truncate font-mono text-[8px] text-cyan/70">{String(record.incident_id ?? record.id ?? record.alert_id ?? "Evidence record")}</span>
                        </div>
                        <pre className="whitespace-pre-wrap break-words font-mono text-[9px] leading-5 text-slate-400">{JSON.stringify(record, null, 2)}</pre>
                      </div>
                    ))}
                  </div>
                ) : (
                  <EmptyState title="No matching records" description="The query was supported, but no persisted records matched it." />
                )}
              </div>
            </div>
          ) : (
            <div className="flex min-h-[360px] items-center justify-center p-6">
              <EmptyState title="Ask a question to begin" description="Results are taken from stored records and retain their simulated session provenance." />
            </div>
          )}
        </Card>
      </div>

      <div className="mt-5 rounded-xl border border-amber/15 bg-amber/[0.04] px-4 py-3 text-[10px] leading-5 text-amber/75">
        Analyst responses are deterministic record lookups. This interface is not an AI prediction system and cannot assess live events.
      </div>
    </div>
  );
}
