import type { Metadata } from "next";
import { LiveTranscriptionBar } from "@/components/LiveTranscriptionBar";
import { LiveTranscriptionProvider } from "@/components/LiveTranscriptionContext";
import "./globals.css";

export const metadata: Metadata = {
  title: "Syntra – Meeting Intelligence Platform",
  description:
    "Enterprise meeting intelligence platform with Google Calendar, Google Meet REST API, and role-based organization analytics.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <LiveTranscriptionProvider>
          {children}
          <LiveTranscriptionBar />
        </LiveTranscriptionProvider>
      </body>
    </html>
  );
}
