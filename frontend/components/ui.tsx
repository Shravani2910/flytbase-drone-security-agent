import type { ReactNode } from "react";
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  CircleDot,
  LoaderCircle,
  ShieldCheck,
} from "lucide-react";

import { humanize } from "@/lib/format";

const severityStyles: Record<string, string> = {
  CRITICAL: "border-rose-400/25 bg-rose-400/10 text-rose-300",
  HIGH: "border-orange-300/25 bg-orange-300/10 text-orange-200",
  MEDIUM: "border-amber/25 bg-amber/10 text-amber",
  LOW: "border-sky-300/25 bg-sky-300/10 text-sky-200",
  INFO: "border-slate-400/20 bg-slate-400/[0.07] text-slate-300",
};

export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-2xl border border-edge bg-panel shadow-[0_12px_42px_rgba(0,0,0,.12)] ${className}`}
    >
      {children}
    </section>
  );
}

export function SectionHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <div className="mb-2 flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.2em] text-cyan">
          <span className="h-px w-5 bg-cyan/70" />
          {eyebrow}
        </div>
        <h1 className="text-[25px] font-semibold tracking-[-0.035em] text-slate-100 sm:text-[30px]">
          {title}
        </h1>
        {description && (
          <p className="mt-2 max-w-3xl text-[13px] leading-6 text-muted">{description}</p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function ProvenanceBadge({
  source,
  compact = false,
}: {
  source: string;
  compact?: boolean;
}) {
  const simulated = source === "SIMULATED";
  return (
    <span
      title={`Evidence provenance: ${humanize(source)}`}
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border font-bold uppercase tracking-[0.1em] ${
        compact ? "px-2 py-1 text-[8px]" : "px-2.5 py-1.5 text-[9px]"
      } ${
        simulated
          ? "border-amber/20 bg-amber/[0.07] text-amber"
          : "border-cyan/20 bg-cyan/[0.07] text-cyan"
      }`}
    >
      {simulated ? <CircleDot size={11} /> : <ShieldCheck size={11} />}
      {humanize(source)}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string | null | undefined }) {
  const value = severity?.toUpperCase() ?? "UNRATED";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[9px] font-bold uppercase tracking-[0.12em] ${
        severityStyles[value] ?? "border-edge bg-white/[0.04] text-slate-300"
      }`}
    >
      <span className="size-1 rounded-full bg-current" />
      {value}
    </span>
  );
}

export function StatCard({
  label,
  value,
  note,
  icon,
  accent = "cyan",
  trend,
}: {
  label: string;
  value: number | string;
  note: string;
  icon: ReactNode;
  accent?: "cyan" | "amber" | "rose" | "blue";
  trend?: "up" | "down";
}) {
  const accents = {
    cyan: "text-cyan bg-cyan/10 border-cyan/15",
    amber: "text-amber bg-amber/10 border-amber/15",
    rose: "text-danger bg-danger/10 border-danger/15",
    blue: "text-sky-300 bg-sky-300/10 border-sky-300/15",
  };
  return (
    <Card className="group relative overflow-hidden p-4 transition hover:-translate-y-0.5 hover:border-slate-500/30 sm:p-5">
      <div className="absolute -right-8 -top-8 size-24 rounded-full bg-white/[0.015] blur-2xl transition group-hover:bg-white/[0.035]" />
      <div className="relative flex items-start justify-between gap-3">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-[0.15em] text-muted">
            {label}
          </div>
          <div className="mt-3 text-[30px] font-semibold leading-none tracking-[-0.05em] text-slate-100">
            {value}
          </div>
          <div className="mt-3 flex items-center gap-1.5 text-[10px] text-slate-500">
            {trend === "up" ? (
              <ArrowUpRight size={12} className="text-cyan" />
            ) : trend === "down" ? (
              <ArrowDownRight size={12} className="text-amber" />
            ) : null}
            {note}
          </div>
        </div>
        <div
          className={`grid size-9 place-items-center rounded-xl border ${accents[accent]}`}
        >
          {icon}
        </div>
      </div>
    </Card>
  );
}

export function PanelHeading({
  title,
  detail,
  action,
}: {
  title: string;
  detail?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-edge px-4 py-4 sm:px-5">
      <div>
        <h2 className="text-[13px] font-semibold text-slate-200">{title}</h2>
        {detail && <p className="mt-1 text-[10px] leading-4 text-muted">{detail}</p>}
      </div>
      {action}
    </div>
  );
}

export function LoadingState({ label = "Loading persisted records" }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex min-h-44 flex-col items-center justify-center gap-3 rounded-2xl border border-edge bg-panel/70"
    >
      <LoaderCircle size={23} className="animate-spin text-cyan" />
      <span className="text-xs text-muted">{label}</span>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-2xl border border-danger/20 bg-danger/[0.055] p-5 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3">
        <AlertCircle size={17} className="mt-0.5 shrink-0 text-danger" />
        <div>
          <p className="text-[13px] font-semibold text-rose-100">
            Could not load these records
          </p>
          <p className="mt-1 break-words text-[12px] leading-5 text-rose-200/65">
            {message}
          </p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-lg border border-danger/20 px-3 py-2 text-xs font-semibold text-rose-100 hover:bg-danger/10"
        >
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="flex min-h-48 flex-col items-center justify-center px-6 text-center">
      <div className="grid size-11 place-items-center rounded-2xl border border-edge bg-white/[0.025] text-slate-500">
        <CheckCircle2 size={19} />
      </div>
      <h3 className="mt-3 text-[13px] font-semibold text-slate-300">{title}</h3>
      <p className="mt-1 max-w-md text-[11px] leading-5 text-muted">{description}</p>
    </div>
  );
}

export function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Array<{ label: string; value: string }>;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
        {label}
      </span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="h-10 w-full rounded-xl border border-edge bg-[#0b1722] px-3 text-[12px] text-slate-200 outline-none transition focus:border-cyan/40 focus:ring-2 focus:ring-cyan/10"
      >
        {options.map((option) => (
          <option value={option.value} key={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function ProvenanceNotice({ text }: { text: string }) {
  return (
    <div className="flex items-start gap-2.5 rounded-xl border border-amber/15 bg-amber/[0.045] px-3.5 py-3 text-[11px] leading-5 text-amber/80">
      <CircleDot size={14} className="mt-0.5 shrink-0" />
      <span>{text}</span>
    </div>
  );
}
