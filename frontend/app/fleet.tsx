"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import IncidentMap, { type MapArea, type MapUnit } from "./incident-map";
import { categoryLabel } from "./report-format";
import { useApiData } from "./use-api-data";

const types: Record<string, string> = {
  ambulance: "Ambulance", fire_truck: "Fire truck", rescue: "Rescue", police: "Police",
};
type Unit = MapUnit & { speed_kmh: number };
type Editor = Unit | "new" | null;

function UnitForm({ unit, area, onSaved, onCancel }: {
  unit?: Unit; area: MapArea; onSaved: (unit: Unit) => void; onCancel: () => void;
}) {
  const [active, setActive] = useState(unit?.active ?? true);
  const [status, setStatus] = useState(unit?.status ?? "available");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const fields = new FormData(event.currentTarget);
    const values = {
      name: String(fields.get("name")).trim(), unit_type: String(fields.get("unit_type")),
      latitude: Number(fields.get("latitude")), longitude: Number(fields.get("longitude")),
      speed_kmh: Number(fields.get("speed_kmh")), status, active,
    };
    const changes = Object.fromEntries(Object.entries(values).filter(([field, value]) =>
      !unit || unit[field as keyof typeof values] !== value));
    if (!Object.keys(changes).length) { onCancel(); return; }
    setSaving(true);
    setError("");
    try {
      const response = await fetch(unit ? `/api/units/${unit.id}` : "/api/units", {
        method: unit ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json", "X-Rapid-Portal": "staff" },
        body: JSON.stringify(changes),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Check the unit details and demo coordinates.");
      onSaved(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Couldn’t save this unit.");
    } finally {
      setSaving(false);
    }
  }

  return <form className="panel office-section office-response-form" onSubmit={save}>
    <h2>{unit ? `Edit ${unit.name}` : "Add a unit"}</h2>
    <fieldset disabled={saving} className="fleet-fields">
      <label>Unit name<input name="name" required maxLength={40} defaultValue={unit?.name} /></label>
      <label>Type<select name="unit_type" defaultValue={unit?.unit_type ?? "ambulance"}>
        {Object.entries(types).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>Latitude<input name="latitude" type="number" step="any" required min={area.south} max={area.north} defaultValue={unit?.latitude} /></label>
      <label>Longitude<input name="longitude" type="number" step="any" required min={area.west} max={area.east} defaultValue={unit?.longitude} /></label>
      <label>Speed (km/h)<input name="speed_kmh" type="number" step="any" min={0} required defaultValue={unit?.speed_kmh ?? 40} /></label>
      <label>Availability<select value={status} disabled={!active} onChange={e => setStatus(e.target.value)}>
        <option value="available">Available</option><option value="unavailable">Unavailable</option>
      </select></label>
      <label className="fleet-active"><input type="checkbox" checked={active} onChange={e => {
        setActive(e.target.checked);
        if (!e.target.checked) setStatus("unavailable");
      }} />Active unit</label>
    </fieldset>
    {error && <p role="alert" className="form-error">{error}</p>}
    <div className="fleet-actions">
      <button type="submit" disabled={saving} className="button primary">{saving ? "Saving…" : "Save unit"}</button>
      <button type="button" disabled={saving} className="button secondary" onClick={onCancel}>Cancel</button>
    </div>
  </form>;
}

export default function Fleet({ operator }: { operator: boolean }) {
  const [revision, setRevision] = useState(0);
  const [editing, setEditing] = useState<Editor>(null);
  const [notice, setNotice] = useState("");
  const fleet = useApiData<Unit[]>("/api/units", revision, operator ? 15_000 : 0);
  const area = useApiData<MapArea>("/api/map/area", revision);
  const requirements = useApiData<Record<string, string[]>>("/api/units/requirements", revision);
  const units = fleet?.data;

  function edit(value: Editor) {
    setEditing(value);
    setNotice("");
  }

  return <>
    <header className="office-heading">
      <h1>Emergency fleet</h1>
      <div className="fleet-actions">
        <button type="button" className="button secondary" disabled={editing !== null} onClick={() => setRevision(r => r + 1)}>Refresh</button>
        {!operator && <button type="button" className="button primary" disabled={!area?.data || editing !== null}
          onClick={() => edit("new")}>Add unit</button>}
      </div>
    </header>
    {notice && <p role="status" className="form-notice">{notice}</p>}
    {!operator && editing && area?.data && <UnitForm key={editing === "new" ? "new" : editing.id}
      unit={editing === "new" ? undefined : editing} area={area.data} onCancel={() => edit(null)}
      onSaved={unit => { setEditing(null); setNotice(`${unit.name} saved.`); setRevision(r => r + 1); }} />}
    {fleet?.error && <p role="alert" className="form-error">{fleet.error}</p>}
    {!fleet && <p role="status">Loading fleet…</p>}
    {units && <section className="panel office-section">
      <h2>Units ({units.length})</h2>
      <div className="office-table-wrap"><table className="office-table">
        <thead><tr><th>Unit</th><th>Type</th><th>Status</th><th>Coordinates</th><th>Speed</th>{!operator && <th>Action</th>}</tr></thead>
        <tbody>{units.map(unit => <tr key={unit.id}>
          <th scope="row">{unit.name}</th><td>{types[unit.unit_type] ?? unit.unit_type}</td>
          <td className="office-severity">{unit.active ? unit.status : "Inactive"}</td>
          <td>{unit.latitude}, {unit.longitude}</td><td>{unit.speed_kmh} km/h</td>
          {!operator && <td><button className="office-inline-link" aria-label={`Edit ${unit.name}`}
            disabled={editing !== null || !area?.data || !["available", "unavailable"].includes(unit.status)}
            onClick={() => edit(unit)}>Edit</button></td>}
        </tr>)}</tbody>
      </table></div>
    </section>}
    {area?.error && <p role="alert" className="form-error">{area.error}</p>}
    {area?.data && units && <section className="panel office-section"><h2>Unit locations</h2>
      <IncidentMap area={area.data} units={units} />
    </section>}
    {requirements?.error && <p role="alert" className="form-error">{requirements.error}</p>}
    {requirements?.data && <details className="panel office-section">
      <summary>Unit requirements by incident</summary>
      <dl className="office-details">{Object.entries(requirements.data).map(([category, needed]) =>
        <div key={category}><dt>{categoryLabel(category)}</dt><dd>{needed.map(type => types[type]).join(" + ")}</dd></div>
      )}</dl>
    </details>}
  </>;
}
