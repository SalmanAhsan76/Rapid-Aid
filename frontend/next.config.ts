import type { NextConfig } from "next";

const apiUrl = (
  process.env.RAPID_AID_API_URL?.trim() || process.env.NEXT_PUBLIC_API_URL?.trim() || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

if (process.env.VERCEL && !/^https:\/\/[a-z0-9.-]+$/i.test(apiUrl)) {
  throw new Error("Set RAPID_AID_API_URL to the Render HTTPS origin before deploying.");
}

const config: NextConfig = {
  async rewrites() {
    return [
      { source: "/api/health", destination: `${apiUrl}/health` },
      { source: "/api/facilities/:path*", destination: `${apiUrl}/facilities/:path*` },
      { source: "/api/account/:path*", destination: `${apiUrl}/auth/:path*` },
      { source: "/api/office/:path*", destination: `${apiUrl}/office/:path*` },
      { source: "/api/map/:path*", destination: `${apiUrl}/map/:path*` },
      { source: "/api/units", destination: `${apiUrl}/units` },
      { source: "/api/units/:path*", destination: `${apiUrl}/units/:path*` },
      { source: "/api/emergencies", destination: `${apiUrl}/emergencies` },
      { source: "/api/emergencies/:path*", destination: `${apiUrl}/emergencies/:path*` },
    ];
  },
};

export default config;
