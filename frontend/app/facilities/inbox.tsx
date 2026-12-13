"use client";

import { useEffect, useRef, useState } from "react";
import BrowserAlerts from "./browser-alerts";
import { androidPortal } from "../android-location";
import IncidentMap, { type MapArea, type MapReport } from "../incident-map";
import { useApiData } from "../use-api-data";
import { categoryLabel, dateTime } from "../report-format";
import { type Facility, facilityTypes } from "./types";

type Alert = MapReport & {
  priority: string; description: string; created_at: string; affected_people: number; immediate_danger: boolean;
  severity: string;
  reporter: {name: string; age: number | null; phone: string | null; emergency_contact_name: string | null;
    emergency_contact_phone: string | null; emergency_contact_relation: string | null; blood_group: string | null;
    medical_history: string | null; disability: string | null};
  acknowledged: boolean; distance_m: number; route: [number, number][];
};

export default function FacilityInbox({ busy, message, onSignOut }: {busy: boolean; message: string; onSignOut: () => void}) {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [open, setOpen] = useState<number>();
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const latest = useRef<number | undefined>(undefined);
  const inbox = useApiData<{facility: Facility; alerts: Alert[]; more: boolean}>(`/api/facilities/inbox?offset=${offset}`, revision, 5000);
  const area = useApiData<MapArea>("/api/map/area");
  const data = inbox?.data;
  const approvedId = data?.facility.status === "approved" ? data.facility.id : undefined;
  useEffect(() => {
    if (approvedId && androidPortal()) window.location.assign("rapidaid://alerts/enable");
  }, [approvedId]);
  useEffect(() => {
    if (!data || offset !== 0) return;
    const id = data.alerts[0]?.id ?? 0;
    if (latest.current !== undefined && id > latest.current) setNotice(`New incident received · Report #${id}`);
    latest.current = id;
  }, [data, offset]);

  async function acknowledge(id: number) {
    setSaving(true); setProblem("");
    try {
      const response = await fetch(`/api/facilities/alerts/${id}/acknowledge`, {method: "POST"});
      if (!response.ok) throw new Error("Couldn’t acknowledge this alert. Refresh and try again.");
      setRevision(n => n + 1);
    } catch (err) { setProblem(err instanceof Error ? err.message : "Request failed."); }
    finally { setSaving(false); }
  }

  return <main className="frame facility-workspace"><header className="office-heading response-banner station-banner"><div>
    <p className="simulation-label">{data?.facility.name || "Facility portal"}</p><h1>Incident inbox</h1>
    {data && <p>{facilityTypes[data.facility.kind]} · {data.facility.status}</p>}
    <a className="map-credit" href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>
  </div><button className="text-button" disabled={busy} onClick={() => {
    if (androidPortal()) window.location.assign("rapidaid://alerts/stop");
    onSignOut();
  }}>Sign out</button></header>
    {(problem || message || inbox?.error) && <p role="alert" className="form-error">{problem || message || inbox?.error}</p>}
    {notice && <p role="status" className="form-notice">{notice}</p>}
    {!inbox && <p role="status">Loading inbox…</p>}
    {data && (data.facility.status !== "approved" ? <section className="panel"><h2>{data.facility.status === "pending" ? "Awaiting approval" : "Registration declined"}</h2>
      <p>{data.facility.status === "pending" ? "Your application is with Rapid AID Office. This screen updates when it is reviewed." : "Contact your simulation administrator about this registration."}</p></section>
      : <><div className="inbox-totals" aria-label="Assignments on this page">
        <div><strong>{data.alerts.filter(a => !a.acknowledged && a.status !== "resolved").length}</strong><span>Awaiting acknowledgement</span></div>
        <div><strong>{data.alerts.filter(a => a.acknowledged).length}</strong><span>Acknowledged</span></div>
        </div>
        <p className="panel-copy">{offset || data.more ? "Counts cover this page. " : ""}Assignments update automatically.</p>
        <BrowserAlerts facilityId={data.facility.id} />
        {!data.alerts.length && <div className="panel facility-card"><h2>No assigned alerts</h2><p>Matching simulated incidents will appear here.</p></div>}
        {data.alerts.map(alert => <article className="panel facility-card" key={alert.id}>
          <div className="facility-alert-head"><p className="simulation-label">Report #{alert.id} · {alert.priority} priority</p><time>{dateTime(alert.created_at)}</time></div>
          <h2>{categoryLabel(alert.category)}</h2><p>{alert.description}</p>
          <dl className="station-details">
            <div><dt>Reported by</dt><dd>{alert.reporter.name} · {alert.reporter.age === null ? "Age unavailable" : `${alert.reporter.age} years old`}</dd></div>
            <div><dt>Reporter phone</dt><dd>{alert.reporter.phone || "Not provided"}</dd></div>
            <div><dt>Reported severity</dt><dd>{alert.severity}</dd></div>
            <div><dt>People affected</dt><dd>{alert.affected_people} · {alert.immediate_danger ? "Immediate danger" : "No immediate danger reported"}</dd></div>
            {alert.reporter.emergency_contact_name && <div><dt>Emergency contact</dt><dd>{alert.reporter.emergency_contact_name} ({alert.reporter.emergency_contact_relation}) · {alert.reporter.emergency_contact_phone}</dd></div>}
            {alert.reporter.blood_group && <div><dt>Blood group</dt><dd>{alert.reporter.blood_group}</dd></div>}
            {alert.reporter.medical_history && <div><dt>Medical history</dt><dd>{alert.reporter.medical_history}</dd></div>}
            {alert.reporter.disability && <div><dt>Accessibility needs</dt><dd>{alert.reporter.disability}</dd></div>}
          </dl>
          <div className="facility-controls"><button className="button secondary" onClick={() => setOpen(open === alert.id ? undefined : alert.id)} aria-expanded={open === alert.id}>
            {open === alert.id ? "Hide route" : "View details and route"}</button>
            {alert.acknowledged ? <span>Acknowledged</span> : alert.status !== "resolved" && <button className="button primary" disabled={saving} onClick={() => acknowledge(alert.id)}>Acknowledge</button>}
          </div>
          {open === alert.id && <section className="facility-route"><h3>Station to incident</h3>
            <p>{(alert.distance_m / 1000).toFixed(2)} km by mapped road · {alert.affected_people} affected · {alert.immediate_danger ? "Immediate danger reported" : "No immediate danger reported"}</p>
            <p>Incident location · {alert.latitude.toFixed(5)}, {alert.longitude.toFixed(5)}</p>
            {area?.data && <IncidentMap area={area.data} point={data.facility} facilityPoint reports={[alert]} route={alert.route} />}
            {area?.error && <p role="alert">{area.error}</p>}
          </section>}
        </article>)}
        {(offset > 0 || data.more) && <div className="facility-controls"><button className="button secondary" disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous</button>
          <button className="button secondary" disabled={!data.more} onClick={() => setOffset(offset + 20)}>Next</button></div>}</>)}
  </main>;
}
