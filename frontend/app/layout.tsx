import type { Metadata, Viewport } from "next";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";

export const metadata: Metadata = {
  title: { default: "MediBot — health information with sources", template: "%s · MediBot" },
  description:
    "An AI health-information assistant that answers from NIH and CDC sources, shows its citations and can pass your conversation to a clinician for review. Not a substitute for professional care.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0f766a" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen font-sans">
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-white focus:px-3 focus:py-2 focus:shadow">
          Skip to content
        </a>
        <AuthProvider>
          <div id="main">{children}</div>
        </AuthProvider>
      </body>
    </html>
  );
}
