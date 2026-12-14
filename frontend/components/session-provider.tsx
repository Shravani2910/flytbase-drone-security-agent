"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { api } from "@/lib/api";
import type { DemoSessionResponse } from "@/lib/types";

interface SessionContextValue {
  sessionData: DemoSessionResponse | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [sessionData, setSessionData] = useState<DemoSessionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const reload = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .runDemo(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setSessionData(result);
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setSessionData(null);
          setError(cause instanceof Error ? cause.message : "The session could not be loaded.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [revision]);

  const value = useMemo(
    () => ({ sessionData, loading, error, reload }),
    [sessionData, loading, error, reload],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const context = useContext(SessionContext);
  if (!context) {
    throw new Error("useSession must be used inside SessionProvider");
  }
  return context;
}
