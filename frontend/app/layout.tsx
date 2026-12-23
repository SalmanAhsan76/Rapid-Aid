import type { Metadata, Viewport } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Rapid AID",
  description: "Emergency response simulation",
};

export const viewport: Viewport = {
  colorScheme: "light dark",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6f7f2" },
    { media: "(prefers-color-scheme: dark)", color: "#101b18" },
  ],
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <header className="site-header">
          <div className="frame header-row">
            <Link className="brand" href="/">
              <span className="brand-mark" aria-hidden="true">+</span>
              Rapid AID
            </Link>
            <Link className="home-navigation" href="/">← Back to home</Link>
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
