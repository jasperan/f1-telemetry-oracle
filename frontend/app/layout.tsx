import type { Metadata } from "next";
import "./globals.css";
import ConnectionStatus from "@/components/ConnectionStatus";

export const metadata: Metadata = {
  title: "F1 Telemetry Oracle -- Race Engineer AI",
  description:
    "AI-powered F1 race engineer dashboard with live telemetry, sim vs real comparison, and strategy advice. Backed by Oracle 23ai.",
  icons: {
    icon: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='7' fill='%23131316'/><path d='M6.5 22a9.5 9.5 0 0 1 19 0' fill='none' stroke='%234cb8d4' stroke-width='3' stroke-linecap='round'/><path d='M16 20.5V13' stroke='%23e8e8ed' stroke-width='2.5' stroke-linecap='round'/></svg>",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <head>
        <link
          href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap"
          rel="stylesheet"
        />
        <meta property="og:title" content="F1 Telemetry Oracle" />
        <meta property="og:description" content="AI-powered F1 race engineer dashboard backed by Oracle 23ai" />
      </head>
      <body className="min-h-screen bg-race-bg font-sans text-race-text">
        {/* Noise overlay for texture */}
        <div className="noise-overlay" aria-hidden="true" />

        <a href="#main-content" className="skip-to-content">
          Skip to content
        </a>

        <header className="header-bar h-14 flex items-center px-5 sticky top-0 z-50">
          <nav className="flex items-center gap-4 w-full" aria-label="Primary">
            <div className="flex items-center gap-3">
              <span className="w-2 h-2 rounded-full bg-accent-primary" aria-hidden="true" />
              <h1 className="font-sans text-data-md font-medium text-race-text">
                F1 Telemetry Oracle
              </h1>
              <span className="hidden sm:inline text-data-xs text-race-muted">
                Race engineer
              </span>
            </div>
            <div className="ml-auto flex items-center gap-4">
              <div id="session-selector" />
              <ConnectionStatus />
            </div>
          </nav>
        </header>
        <main id="main-content" className="race-content">{children}</main>
      </body>
    </html>
  );
}
