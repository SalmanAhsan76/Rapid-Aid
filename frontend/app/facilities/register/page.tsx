"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { CredentialsFields, validationMessage } from "../../account-portal";
import IncidentMap, { insideArea, type Point, type MapArea } from "../../incident-map";
import { useApiData } from "../../use-api-data";
import { facilityTypes } from "../types";

export default function RegisterFacility() {
  const [point, setPoint] = useState<Point>();
  const [revision, setRevision] = useState(0);
  const area = useApiData<MapArea>("/api/map/area", revision);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const valid = point && area?.data && insideArea(point, area.data);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || busy) return;
    const { contact_name, address, staff_count, staff_roles, equipment, ...station } = Object.fromEntries(new FormData(event.currentTarget));
    const payload = { ...station, ...point, registration_details: { contact_name, address, staff_count: Number(staff_count), staff_roles, equipment } };
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/facilities/register", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      const result = await response.json().catch(() => null);
      if (response.status !== 201 || result?.status !== "pending") {
        setError(result?.detail && response.status < 500
          ? validationMessage(result.detail)
          : `Registration could not be confirmed (HTTP ${response.status}). Check with the office before submitting again.`);
        return;
      }
      setDone(true);
    } catch { setError("Connection interrupted. Check with the office before submitting again."); }
    finally { setBusy(false); }
  }

  if (done) return <main className="frame portal"><div className="portal-heading">
    <p className="simulation-label">Facility registration</p><h1>Awaiting approval</h1>
    <p>Your application is with Rapid AID Office. Sign in to check its status.</p>
    <Link className="button primary" href="/facilities/sign-in">Facility sign in</Link>
  </div></main>;

  return <main className="frame facility-register"><div className="portal-heading">
    <p className="simulation-label">Facility portal</p><h1>Register a facility</h1>
    <p>Use fictional details. An administrator reviews your station before it can receive simulated incidents.</p>
  </div><form className="panel account-form" onSubmit={submit}>
    <div className="facility-form-grid">
      <fieldset><legend>Station details</legend>
        <label>Facility name<input name="name" maxLength={120} autoComplete="organization" required /></label>
        <label>Service type<select name="kind" defaultValue="" required><option value="" disabled>Select a service</option>
          {Object.entries(facilityTypes).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select></label>
        <label>Street address<input name="address" minLength={4} maxLength={240} autoComplete="street-address" required /></label>
      </fieldset>
      <fieldset><legend>Station contact and sign-in</legend>
        <label>Duty contact name<input name="contact_name" minLength={2} maxLength={120} autoComplete="name" required /></label>
        <label>Contact phone<input name="phone" type="tel" minLength={7} maxLength={35} autoComplete="tel" required /></label>
        <CredentialsFields signup />
      </fieldset>
      <fieldset><legend>Response capacity</legend>
        <label>Staff available per shift<input name="staff_count" type="number" min="0" max="10000" step="1" inputMode="numeric" required /></label>
        <label>Staff roles and numbers<textarea name="staff_roles" rows={3} maxLength={600} placeholder="2 paramedics, 1 driver" required /></label>
        <label>Available vehicles and equipment<textarea name="equipment" rows={3} maxLength={1000} placeholder="1 ambulance, 2 oxygen cylinders" required /></label>
        <small>Enter “None” if no staff or equipment are currently available.</small>
      </fieldset>
      <fieldset><legend>Response entrance</legend><p className="panel-copy">Pin the entrance inside the outlined Islamabad–Rawalpindi area. You can also focus the map, pan with the arrow keys and press Enter.</p>
        {area?.data ? <IncidentMap area={area.data} facilityPoint point={point} onPick={setPoint} />
          : area?.error ? <p role="alert">{area.error} <button type="button" className="text-button" onClick={() => setRevision(n => n + 1)}>Retry</button></p>
          : <p role="status">Loading map…</p>}
        <p role="status" className={point && !valid ? "form-error" : "panel-copy"}>
          {point ? valid ? `Selected entrance · ${point.latitude.toFixed(5)}, ${point.longitude.toFixed(5)}` : "Choose a point inside the demo boundary." : "Tap the map to place the entrance."}
        </p>
      </fieldset>
    </div>
    {error && <p role="alert" className="form-error">{error}</p>}
    <button type="submit" disabled={!valid || busy} className="button primary">{busy ? "Submitting…" : "Submit for approval"}</button>
  </form><p className="switch-mode">Already registered? <Link href="/facilities/sign-in">Sign in</Link></p></main>;
}
