import type { Metadata } from "next";
import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/console-shell";
import { SessionProvider } from "@/components/session-provider";
import "./globals.css";

export const metadata: Metadata = {
  title: "Drone Security Analyst | Operations",
  description:
    "Evidence-led security operations dashboard for a simulated drone monitoring session.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <SessionProvider>
          <ConsoleShell>{children}</ConsoleShell>
        </SessionProvider>
      </body>
    </html>
  );
}
