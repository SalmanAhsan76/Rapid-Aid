"use client";

import FacilityApplications from "./facilities/applications";
import Fleet from "./fleet";
import ManageOperators from "./manage-operators";
import IncidentMap from "./incident-map";
import type { MapArea, MapReport, MapUnit } from "./incident-map";
import Link from "next/link";
import { categoryLabel, dateTime } from "./report-format";
import { useApiData } from "./use-api-data";
import { useState } from "react";
import type { FormEvent } from "react";

export type OfficePage = "overview" | "reports" | "fleet" | "facilities" | "operators";
type ReportStatus = "pending" | "under_review" | "dispatched" | "resolved";
type Person = { id: number; name: string; email: string; active: boolean; created_at: string };
type Report = MapReport & {
  id: number; category: string; severity: string; status: ReportStatus; created_at: string; reporter: string;
  priority: string | null;
};
type ReportDetails = Omit<Report, "reporter"> & {
  description: string; affected_people: number; immediate_danger: boolean; latitude: number; longitude: number;
  priority_reason: string | null; priority_rule_id: string | null; reporter: Person; reporter_phone: string | null;
  responses: { id: number; author: string; status: ReportStatus; created_at: string; note: string }[];
};
type UserDetails = {
  user: Person;
  profile: {
    birthplace: string; phone: string; emergency_contact_name: string; emergency_contact_phone: string;
    emergency_contact_relation: string; blood_group: string | null; medical_history: string | null; disability: string | null;
  } | null;
};
type Overview = {
  api: string; database: string; database_version?: string; sqlite_version: string | null; users: number; reports: number; pending: number; resolved: number;
};
type List<T> = { items: T[]; more: boolean };

const statuses: Record<ReportStatus, string> = {
  pending: "Pending", under_review: "Under review", dispatched: "Dispatched", resolved: "Resolved",
};

const transitions: Record<ReportStatus, ReportStatus[]> = {
  pending: ["pending", "under_review"],
  under_review: ["under_review", "dispatched", "resolved"],
  dispatched: ["dispatched", "resolved"],
  resolved: ["resolved"],
};

export default function OfficeDashboard({ page, operator, account, busy, message, onSignOut }: {
  page: OfficePage; operator: boolean; account: { name: string }; busy: boolean; message: string; onSignOut: () => void;
}) {
  return (
    <main className="frame office-layout">
      <aside className="office-sidebar">
        <p className="simulation-label">{operator ? "Rapid AID Operations" : "Rapid AID Office"}</p>
        <nav aria-label={operator ? "Operations navigation" : "Office navigation"}>
          {!operator && <Link href="/office" aria-current={page === "overview" ? "page" : undefined}>Overview</Link>}
          <Link href={operator ? "/operations" : "/office/reports"} aria-current={page === "reports" ? "page" : undefined}>Emergency reports</Link>
          {!operator && <Link href="/office/facilities" aria-current={page === "facilities" ? "page" : undefined}>Facilities</Link>}
          {!operator && <Link href="/office/operators" aria-current={page === "operators" ? "page" : undefined}>Manage Operators</Link>}
          <Link href={operator ? "/operations/fleet" : "/office/fleet"} aria-current={page === "fleet" ? "page" : undefined}>Fleet</Link>
        </nav>
        <div className="office-account">
          <span>{account.name}</span>
          <button className="text-button" type="button" disabled={busy} onClick={onSignOut}>{busy ? "Signing out…" : "Sign out"}</button>
        </div>
      </aside>
      <div className="office-content">
        {message && <p className="form-error" role="alert">{message}</p>}
        {page === "overview" && <OfficeOverview />}
        {page === "facilities" && !operator && <FacilityApplications />}
        {page === "operators" && !operator && <ManageOperators />}
        {page === "reports" && <OfficeReports operator={operator} />}
        {page === "fleet" && <Fleet operator={operator} />}
      </div>
    </main>
  );
}

function OfficeOverview() {
  const [revision, setRevision] = useState(0);
  const overview = useApiData<Overview>("/api/office/overview", revision, 15_000);
  const data = overview?.data;
  return (
    <>
      <header className="office-heading">
        <div><h1>Office overview</h1><p>Simulation activity and registered users</p></div>
      </header>
      {overview?.error && <p className="form-error" role="alert">{overview.error}</p>}
      {!overview && <p role="status">Loading overview…</p>}
      {data && (
        <>
          <dl className="office-metrics">
            <div><dt>Registered users</dt><dd>{data.users}</dd></div>
            <div><dt>All reports</dt><dd>{data.reports}</dd></div>
            <div><dt>Pending review</dt><dd>{data.pending}</dd></div>
            <div><dt>Resolved</dt><dd>{data.resolved}</dd></div>
          </dl>
          <section className="panel office-system">
            <h2>System status</h2>
            <dl className="office-details">
              <div><dt>API</dt><dd>{data.api} · Responding</dd></div>
              <div><dt>Database</dt><dd>{data.database} · Connected</dd></div>
              <div><dt>{data.database} version</dt><dd>{data.database_version ?? data.sqlite_version}</dd></div>
            </dl>
          </section>
        </>
      )}
      <UserDirectory onChanged={() => setRevision(value => value + 1)} />
    </>
  );
}

function Pagination({ offset, more, onChange }: { offset: number; more: boolean; onChange: (offset: number) => void }) {
  if (offset === 0 && !more) return null;
  return (
    <div className="office-pagination" aria-label="Pagination">
      <button className="button secondary" type="button" disabled={offset === 0} onClick={() => onChange(offset - 20)}>Previous</button>
      <span>Page {offset / 20 + 1}</span>
      <button className="button secondary" type="button" disabled={!more} onClick={() => onChange(offset + 20)}>Next</button>
    </div>
  );
}

function UserDirectory({ onChanged }: { onChanged: () => void }) {
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const [revision, setRevision] = useState(0);
  const [removing, setRemoving] = useState(false);
  const [removalMessage, setRemovalMessage] = useState("");
  const [removalError, setRemovalError] = useState("");
  const people = useApiData<List<Person>>(`/api/office/users?offset=${offset}&search=${encodeURIComponent(search)}`, revision);
  const details = useApiData<UserDetails>(selected === null ? null : `/api/office/users/${selected}`);
  const person = details?.data;

  async function removeUser(user: Person) {
    if (removing || !window.confirm(`Remove ${user.name} (${user.email})? Their login and sessions will be disabled and existing incident history will be preserved.`)) return;
    setRemoving(true);
    setRemovalError("");
    setRemovalMessage("");
    try {
      const response = await fetch(`/api/office/users/${user.id}/remove`, {
        method: "POST", headers: { "X-Rapid-Portal": "staff" },
      });
      if (!response.ok) {
        const result = await response.json().catch(() => null);
        throw new Error(typeof result?.detail === "string" ? result.detail : "Unable to remove this account.");
      }
      setSelected(null);
      setOffset(0);
      setRevision(value => value + 1);
      onChanged();
      setRemovalMessage("User account removed.");
    } catch (error) {
      setRemovalError(error instanceof Error ? error.message : "Unable to remove this account.");
    } finally {
      setRemoving(false);
    }
  }

  return (
    <section className="panel office-section">
      <div className="office-section-heading">
        <h2>User directory</h2>
        <form className="office-search" onSubmit={(event) => {
          event.preventDefault();
          setSearch(String(new FormData(event.currentTarget).get("search") ?? ""));
          setOffset(0);
          setSelected(null);
        }}>
          <label className="sr-only" htmlFor="office-search">Search by name or email</label>
          <input id="office-search" name="search" type="search" maxLength={120} placeholder="Search name or email" />
          <button className="button secondary" type="submit">Search</button>
        </form>
      </div>
      {removalMessage && <p className="form-notice" role="status">{removalMessage}</p>}
      {removalError && <p className="form-error" role="alert">{removalError}</p>}
      {!people && <p role="status">Loading users…</p>}
      {people?.error && <p className="form-error" role="alert">{people.error}</p>}
      {people?.data && (
        <>
          {people.data.items.length === 0 ? <p className="panel-copy">No matching users.</p> : (
            <div className="office-table-wrap">
              <table className="office-table">
                <thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Account</th><th scope="col">Joined</th><th scope="col">Actions</th></tr></thead>
                <tbody>{people.data.items.map((user) => (
                  <tr key={user.id}>
                    <td><button className="office-inline-link" type="button" onClick={() => setSelected(user.id)}>{user.name}</button></td>
                    <td>{user.email}</td><td>{user.active ? "Active" : "Inactive"}</td><td>{dateTime(user.created_at)}</td>
                    <td><button type="button" className="button secondary" disabled={removing} onClick={() => void removeUser(user)}>Remove account</button></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
          <Pagination offset={offset} more={people.data.more} onChange={(next) => {
            setOffset(next);
            setSelected(null);
          }} />
        </>
      )}
      {selected !== null && !details && <p role="status">Loading profile…</p>}
      {details?.error && <p className="form-error" role="alert">{details.error}</p>}
      {person && (
        <section className="office-record">
          <div className="office-section-heading">
            <h3>{person.user.name}</h3>
            <button type="button" className="text-button" onClick={() => setSelected(null)}>Close profile</button>
          </div>
          <dl className="office-details">
            <div><dt>Email</dt><dd>{person.user.email}</dd></div>
            {person.profile && (
              <>
                <div><dt>Phone</dt><dd>{person.profile.phone}</dd></div>
                <div><dt>Place of birth</dt><dd>{person.profile.birthplace}</dd></div>
                <div><dt>Emergency contact</dt><dd>{person.profile.emergency_contact_name} ({person.profile.emergency_contact_relation})</dd></div>
                <div><dt>Contact phone</dt><dd>{person.profile.emergency_contact_phone}</dd></div>
                <div><dt>Blood group</dt><dd>{person.profile.blood_group || "—"}</dd></div>
                <div><dt>Medical history</dt><dd>{person.profile.medical_history || "—"}</dd></div>
                <div><dt>Accessibility needs</dt><dd>{person.profile.disability || "—"}</dd></div>
              </>
            )}
          </dl>
        </section>
      )}
    </section>
  );
}

function OfficeReports({ operator }: { operator: boolean }) {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const [revision, setRevision] = useState(0);
  const query = new URLSearchParams({ offset: String(offset) });
  if (status) query.set("status", status);
  const reports = useApiData<List<Report>>(`/api/office/reports?${query}`, revision);
  const area = useApiData<MapArea>("/api/map/area", revision);
  const units = useApiData<MapUnit[]>("/api/units", revision, 15_000);
  const visibleReport = reports?.data?.items.find((report) => report.id === selected);
  const details = useApiData<ReportDetails>(visibleReport ? `/api/office/reports/${visibleReport.id}` : null, revision);

  return (
    <>
      <header className="office-heading">
        <div><h1>{operator ? "Incident queue" : "Emergency reports"}</h1><p>{operator ? "Review reports in priority order and record your assessment." : "Review simulated incidents and record response updates."}</p></div>
        <button className="button secondary" type="button" onClick={() => setRevision((version) => version + 1)}>Refresh</button>
      </header>
      <section className="panel office-section">
        <div className="office-section-heading">
          <h2>Report queue</h2>
          <label className="office-filter">Status
            <select value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); setSelected(null); }}>
              <option value="">All statuses</option>
              {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </div>
        {!reports && <p role="status">Loading reports…</p>}
        {reports?.error && <p className="form-error" role="alert">{reports.error}</p>}
        {reports?.data && (
          <>
            {reports.data.items.length === 0 ? <p className="panel-copy">No reports match this view.</p> : (
              <div className="office-table-wrap">
                <table className="office-table">
                  <thead><tr><th scope="col">Report</th><th scope="col">Reporter</th><th scope="col">Priority</th><th scope="col">Status</th><th scope="col">Submitted</th></tr></thead>
                  <tbody>{reports.data.items.map((report) => (
                    <tr key={report.id}>
                      <td><button type="button" className="office-inline-link" onClick={() => setSelected(report.id)}>#{report.id} · {categoryLabel(report.category)}</button></td>
                      <td>{report.reporter}</td><td><Priority value={report.priority} /></td>
                      <td><span className="office-status" data-status={report.status}>{statuses[report.status]}</span></td>
                      <td>{dateTime(report.created_at)}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            <Pagination offset={offset} more={reports.data.more} onChange={(next) => {
              setOffset(next);
              setSelected(null);
            }} />
          </>
        )}
      </section>
      <section className="panel office-section">
        <h2>Incident map</h2>
        <p className="panel-copy">Showing incidents on this queue page and simulated unit locations.</p>
        {area?.error && <p className="form-error" role="alert">{area.error}</p>}
        {units?.error && <p className="form-error" role="alert">Unit locations unavailable. {units.error}</p>}
        {area?.data ? <IncidentMap area={area.data} reports={reports?.data?.items} units={units?.data}
          selectedReport={visibleReport} onSelect={setSelected} /> : !area?.error && <p role="status">Loading map…</p>}
      </section>
      {visibleReport && !details && <p role="status">Loading report details…</p>}
      {details?.error && <p className="form-error" role="alert">{details.error}</p>}
      {details?.data && <ReportRecord key={`${details.data.id}:${revision}`} report={details.data} operator={operator} onSave={() => setRevision((version) => version + 1)} />}
    </>
  );
}

function Priority({ value }: { value: string | null }) {
  return <span className="office-status office-severity priority-badge" data-priority={value ?? undefined}>{value || "Unassigned"}</span>;
}

function ReportRecord({ report, operator, onSave }: { report: ReportDetails; operator: boolean; onSave: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const values = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const response = await fetch(`/api/office/reports/${report.id}/responses`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values),
      });
      if (!response.ok) {
        const result = await response.json();
        throw new Error(typeof result.detail === "string" ? result.detail : "Check your response and try again.");
      }
      onSave();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Couldn’t record the response.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="panel office-section">
      <div className="office-section-heading">
        <h2>#{report.id} · {categoryLabel(report.category)}</h2>
        <span className="office-status" data-status={report.status}>{statuses[report.status]}</span>
      </div>
      <p className="office-description">{report.description}</p>
      <dl className="office-details">
        <div><dt>Reporter</dt><dd>{report.reporter.name}</dd></div>
        <div><dt>Email</dt><dd>{report.reporter.email}</dd></div>
        <div><dt>Phone</dt><dd>{report.reporter_phone || "—"}</dd></div>
        <div><dt>Submitted</dt><dd>{dateTime(report.created_at)}</dd></div>
        <div><dt>Coordinates</dt><dd>{report.latitude.toFixed(5)}, {report.longitude.toFixed(5)}</dd></div>
        <div><dt>Severity</dt><dd className="office-severity">{report.severity}</dd></div>
        <div><dt>People affected</dt><dd>{report.affected_people}</dd></div>
        <div><dt>Immediate danger</dt><dd>{report.immediate_danger ? "Yes" : "No"}</dd></div>
      </dl>
      <section className="office-record priority-assessment" aria-label="Priority assessment">
        <div className="office-section-heading"><h3>Priority assessment</h3><Priority value={report.priority} /></div>
        {report.priority_reason && <p>{report.priority_reason}</p>}
        {report.priority_rule_id && <p className="panel-copy"><code>{report.priority_rule_id}</code></p>}
      </section>
      <div className="office-response-grid">
        <form className="office-response-form" onSubmit={save}>
          <h3>{operator ? "Record a review" : "Record a response"}</h3>
          <label>Status<select name="status" defaultValue={operator && report.status === "pending" ? "under_review" : report.status}>
            {transitions[report.status].filter((status) => !operator || status === report.status || status === "under_review")
              .map((status) => <option key={status} value={status}>{statuses[status]}</option>)}
          </select></label>
          <label>Response note<textarea name="note" rows={4} maxLength={2000} required /></label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save response"}</button>
        </form>
        <section className="office-response-history">
          <h3>Response history</h3>
          {report.responses.length === 0 ? <p className="panel-copy">No responses recorded.</p> : (
            <ol>{report.responses.map((response) => (
              <li key={response.id}>
                <strong>{statuses[response.status]} · {response.author}</strong>
                <div className="panel-copy">{dateTime(response.created_at)}</div>
                <p>{response.note}</p>
              </li>
            ))}</ol>
          )}
        </section>
      </div>
    </article>
  );
}
