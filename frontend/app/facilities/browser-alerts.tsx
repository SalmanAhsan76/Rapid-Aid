"use client";

import { useEffect, useState } from "react";
import { androidPortal } from "../android-location";

export default function BrowserAlerts({ facilityId }: { facilityId: number }) {
  const [permission, setPermission] = useState<NotificationPermission>();
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (!androidPortal() && window.isSecureContext && "Notification" in window && "serviceWorker" in navigator) {
      setPermission(Notification.permission);
    }
  }, []);

  useEffect(() => {
    if (permission !== "granted") return;
    const controller = new AbortController();
    let retry: ReturnType<typeof setTimeout>;
    const key = `rapid-aid-alert-${facilityId}`;
    async function listen() {
      try {
        await navigator.serviceWorker.register("/facility-notices.js", {scope: "/facilities/"});
        const worker = await navigator.serviceWorker.ready;
        let after = Number(localStorage.getItem(key)) || 0;
        while (!controller.signal.aborted) {
          const response = await fetch(`/api/facilities/notifications?account=${facilityId}&after=${after}&wait=16`, {
            signal: controller.signal, cache: "no-store",
          });
          if (response.status === 401 || response.status === 403) return;
          if (!response.ok) throw new Error();
          const batch: {facility_id: number; report_ids: number[]; reports: {id: number; reporter_name: string; reporter_age: number | null; description: string}[]} = await response.json();
          if (batch.facility_id !== facilityId || controller.signal.aborted) return;
          for (const id of batch.report_ids) {
            if (controller.signal.aborted) return;
            const report = batch.reports.find(item => item.id === id);
            const age = report?.reporter_age == null ? "" : `, age ${report.reporter_age}`;
            await worker.showNotification(`New Rapid AID assignment #${id}`, {
              body: report ? `${report.reporter_name}${age} · ${report.description}` : "Open the incident inbox for details.",
              tag: `rapid-aid-${facilityId}-${id}`,
            });
            after = id;
            localStorage.setItem(key, String(id));
          }
          setMessage("");
        }
      } catch {
        if (!controller.signal.aborted) {
          setMessage("Browser alerts disconnected. Reconnecting…");
          retry = setTimeout(listen, 5000);
        }
      }
    }
    void listen();
    return () => { controller.abort(); clearTimeout(retry); };
  }, [facilityId, permission]);

  if (!permission) return null;
  if (permission === "granted") return <p className="panel-copy" role="status">{message || "Browser notifications are on while this inbox is open."}</p>;
  if (permission === "denied") return <p className="panel-copy">Allow notifications in this site’s browser settings to receive desktop alerts.</p>;
  return <button className="text-button" onClick={() => void Notification.requestPermission().then(setPermission)}>Enable browser alerts</button>;
}
