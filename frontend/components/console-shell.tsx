"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  BookOpenCheck,
  ChevronRight,
  ClipboardList,
  FileSearch,
  LayoutDashboard,
  Radio,
  RefreshCw,
  Shield,
  ShieldAlert,
  Waves,
} from "lucide-react";
import type { ReactNode } from "react";

import { useSession } from "@/components/session-provider";
import { ProvenanceBadge } from "@/components/ui";

const navigation = [
  { label: "Overview", href: "/", icon: LayoutDashboard },
  { label: "Incident timeline", href: "/incidents", icon: Activity },
  { label: "Evidence explorer", href: "/evidence", icon: FileSearch },
  { label: "Security alerts", href: "/alerts", icon: ShieldAlert },
  { label: "Analyst", href: "/analyst", icon: BookOpenCheck },
  { label: "Session report", href: "/report", icon: ClipboardList },
];

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

function pageName(pathname: string) {
  if (pathname.startsWith("/incidents/")) return "Incident details";
  return navigation.find((item) => item.href === pathname)?.label ?? "Operations";
}

export function ConsoleShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { sessionData, loading, error, reload } = useSession();
  const session = sessionData?.session;

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[248px] border-r border-edge bg-[#08131d]/90 px-4 py-5 backdrop-blur-xl lg:flex lg:flex-col">
        <Link href="/" className="group flex items-center gap-3 px-2">
          <div className="relative grid size-10 place-items-center rounded-xl border border-cyan/25 bg-cyan/10 text-cyan shadow-[0_0_24px_rgba(102,216,209,.1)]">
            <Shield size={20} strokeWidth={1.8} />
            <span className="absolute -bottom-1 -right-1 size-2.5 rounded-full border-2 border-[#08131d] bg-cyan" />
          </div>
          <div>
            <div className="text-[13px] font-bold tracking-[0.13em] text-slate-100">
              FLYTBASE
            </div>
            <div className="mt-0.5 text-[10px] font-semibold tracking-[0.2em] text-muted">
              SECURITY ANALYST
            </div>
          </div>
        </Link>

        <div className="mt-9 px-3 text-[10px] font-bold uppercase tracking-[0.19em] text-slate-600">
          Operations
        </div>
        <nav className="mt-3 space-y-1" aria-label="Main navigation">
          {navigation.map(({ label, href, icon: Icon }) => {
            const active = isActive(pathname, href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition ${
                  active
                    ? "border border-cyan/15 bg-cyan/[0.09] text-cyan shadow-[inset_2px_0_0_#66d8d1]"
                    : "border border-transparent text-slate-400 hover:bg-white/[0.035] hover:text-slate-100"
                }`}
              >
                <Icon size={16} strokeWidth={1.8} />
                <span>{label}</span>
                {active && <ChevronRight className="ml-auto opacity-70" size={14} />}
              </Link>
            );
          })}
        </nav>

        <div className="mt-auto">
          <div className="rounded-2xl border border-edge bg-panel p-3.5">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-bold tracking-[0.13em] text-slate-400">
                SESSION SOURCE
              </span>
              <Waves size={14} className="text-amber" />
            </div>
            <div className="mt-3">
              <ProvenanceBadge source={session?.source_type ?? "SIMULATED"} />
            </div>
            <p className="mt-3 text-[11px] leading-5 text-muted">
              Fixed scenario data. No live aircraft connection or real-time detections.
            </p>
            <div className="mt-3 flex items-center gap-2 border-t border-edge pt-3 text-[10px] text-slate-500">
              <Radio size={13} />
              <span>Offline demo environment</span>
            </div>
          </div>
          <div className="mt-4 flex items-center justify-between px-2 text-[10px] text-slate-600">
            <span>OPERATIONS CONSOLE</span>
            <span>v1.0</span>
          </div>
        </div>
      </aside>

      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-20 border-b border-edge bg-[#08131d]/80 backdrop-blur-xl">
          <div className="flex min-h-[68px] items-center justify-between gap-4 px-4 sm:px-7">
            <div className="flex min-w-0 items-center gap-3">
              <Link
                href="/"
                className="grid size-9 shrink-0 place-items-center rounded-xl border border-cyan/25 bg-cyan/10 text-cyan lg:hidden"
                aria-label="Drone Security Analyst home"
              >
                <Shield size={18} />
              </Link>
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-muted">
                  Security operations
                  <ChevronRight size={12} />
                  <span className="truncate text-slate-300">{pageName(pathname)}</span>
                </div>
                <div className="mt-1 truncate text-[12px] font-medium text-slate-500">
                  {session?.name ?? "Connecting to demo session"}
                </div>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-2 sm:gap-3">
              <div className="hidden items-center gap-2 rounded-full border border-edge bg-white/[0.025] px-3 py-1.5 sm:flex">
                <span
                  className={`size-1.5 rounded-full ${
                    error ? "bg-danger" : loading ? "animate-pulse bg-amber" : "bg-cyan"
                  }`}
                />
                <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                  {error ? "API unavailable" : loading ? "Syncing demo" : "Session persisted"}
                </span>
              </div>
              <ProvenanceBadge source={session?.source_type ?? "SIMULATED"} compact />
              <button
                type="button"
                onClick={reload}
                disabled={loading}
                aria-label="Refresh simulated session"
                title="Reload persisted demo session"
                className="grid size-9 place-items-center rounded-xl border border-edge bg-white/[0.025] text-slate-400 transition hover:border-cyan/30 hover:text-cyan disabled:cursor-wait disabled:opacity-50"
              >
                <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
              </button>
            </div>
          </div>
          <nav
            className="scrollbar-thin flex gap-1 overflow-x-auto border-t border-edge/70 px-3 py-2 lg:hidden"
            aria-label="Mobile navigation"
          >
            {navigation.map(({ label, href, icon: Icon }) => {
              const active = isActive(pathname, href);
              return (
                <Link
                  key={href}
                  href={href}
                  className={`flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-[11px] font-medium ${
                    active
                      ? "bg-cyan/10 text-cyan"
                      : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                  }`}
                >
                  <Icon size={14} />
                  {label}
                </Link>
              );
            })}
          </nav>
        </header>

        <main className="grid-texture min-h-[calc(100vh-68px)] px-4 py-6 sm:px-7 sm:py-8 xl:px-10">
          <div className="mx-auto max-w-[1480px]">
            {error && (
              <div
                role="alert"
                className="mb-6 flex flex-col gap-3 rounded-2xl border border-danger/20 bg-danger/[0.06] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-start gap-3">
                  <AlertTriangle className="mt-0.5 shrink-0 text-danger" size={17} />
                  <div>
                    <p className="text-[13px] font-semibold text-rose-100">
                      Could not load the simulated session
                    </p>
                    <p className="mt-1 break-words text-[12px] text-rose-200/70">{error}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={reload}
                  className="inline-flex items-center gap-2 self-start rounded-lg border border-danger/20 px-3 py-2 text-xs font-semibold text-rose-100 transition hover:bg-danger/10 sm:self-center"
                >
                  Retry <ArrowUpRight size={13} />
                </button>
              </div>
            )}
            {children}
            <footer className="mt-12 flex flex-col gap-2 border-t border-edge py-5 text-[10px] leading-5 text-slate-600 sm:flex-row sm:items-center sm:justify-between">
              <span>
                DRONE SECURITY ANALYST <span className="px-1 text-slate-700">/</span>{" "}
                EVIDENCE-LED MONITORING
              </span>
              <span className="inline-flex items-center gap-1.5">
                <ShieldAlert size={12} className="text-amber/80" />
                Simulated scenario only · Not a live monitoring system
              </span>
            </footer>
          </div>
        </main>
      </div>
    </div>
  );
}
