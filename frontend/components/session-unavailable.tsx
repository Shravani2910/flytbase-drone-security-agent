"use client";

import { EmptyState, ErrorState, LoadingState } from "@/components/ui";
import { useSession } from "@/components/session-provider";

export function SessionUnavailable() {
  const { sessionData, loading, error, reload } = useSession();
  if (sessionData) return null;
  if (loading) {
    return <LoadingState label="Connecting to the persisted simulated session" />;
  }
  if (error) return <ErrorState message={error} onRetry={reload} />;
  return (
    <EmptyState
      title="No session is available"
      description="The simulated session has not been loaded from the FastAPI backend."
    />
  );
}
