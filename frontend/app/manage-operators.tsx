"use client";

import { useState, type FormEvent } from "react";
import { dateTime } from "./report-format";
import { useApiData } from "./use-api-data";

type Operator = { id: number; name: string; email: string; created_at: string };

export default function ManageOperators() {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [resetFor, setResetFor] = useState<Operator | null>(null);
  const list = useApiData<{items: Operator[]; more: boolean}>(`/api/office/operators?offset=${offset}`, revision);

  async function request(path: string, data: object, success: string) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const response = await fetch(`/api/office/operators${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Rapid-Portal": "staff" },
        body: JSON.stringify(data),
      });
      if (!response.ok) {
        const result = await response.json().catch(() => null);
        throw new Error(typeof result?.detail === "string" ? result.detail : "Check the entries and try again.");
      }
      setNotice(success);
      setOffset(0);
      setRevision(value => value + 1);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to complete the request.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>, operator?: Operator) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const { confirm, ...fields } = Object.fromEntries(new FormData(form));
    if (fields.password !== confirm) {
      setError("Passwords must match.");
      return;
    }
    if (await request(operator ? `/${operator.id}/reset-password` : "", fields,
      operator ? "Password reset. Previous operator sessions are signed out." : "Operator account created.")) {
      form.reset();
      setResetFor(null);
    }
  }

  async function remove(operator: Operator) {
    if (busy || !window.confirm(`Remove operator ${operator.name} (${operator.email})? Their session will be revoked and incident history preserved.`)) return;
    if (await request(`/${operator.id}/remove`, {}, "Operator account removed.")) setResetFor(null);
  }

  return <>
    <header className="office-heading"><h1>Manage Operators</h1></header>
    {notice && <p className="form-notice" role="status">{notice}</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    <section className="panel office-section">
      <h2>Create operator account</h2>
      <form className="account-form" onSubmit={event => void save(event)}>
        <label>Full name<input name="name" required maxLength={120} autoComplete="off" /></label>
        <label>Email<input name="email" required type="email" maxLength={254} autoComplete="off" /></label>
        <label>Password<input name="password" type="password" minLength={12} maxLength={128} required autoComplete="new-password" /></label>
        <label>Confirm password<input name="confirm" type="password" minLength={12} maxLength={128} required autoComplete="new-password" /></label>
        <button className="button primary" disabled={busy}>Create operator</button>
      </form>
    </section>
    <section className="panel office-section">
      <h2>Operator accounts</h2>
      {!list && <p role="status">Loading operators…</p>}
      {list?.error && <p className="form-error" role="alert">{list.error}</p>}
      {list?.data && <>
        {list.data.items.length === 0 ? <p>No active operators.</p> :
          <div className="office-table-wrap"><table className="office-table">
            <thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Joined</th><th scope="col">Actions</th></tr></thead>
            <tbody>{list.data.items.map(operator => <tr key={operator.id}>
              <td>{operator.name}</td><td>{operator.email}</td><td>{dateTime(operator.created_at)}</td>
              <td><div className="actions"><button type="button" className="button secondary" disabled={busy} onClick={() => setResetFor(operator)}>Reset password</button>
                <button type="button" className="button secondary" disabled={busy} onClick={() => void remove(operator)}>Remove operator</button></div></td>
            </tr>)}</tbody>
          </table></div>}
        {(offset > 0 || list.data.more) && <div className="office-pagination">
          <button className="button secondary" disabled={offset === 0 || busy} onClick={() => { setOffset(offset - 20); setResetFor(null); }}>Previous</button>
          <span>Page {offset / 20 + 1}</span>
          <button className="button secondary" disabled={!list.data.more || busy} onClick={() => { setOffset(offset + 20); setResetFor(null); }}>Next</button>
        </div>}
      </>}
      {resetFor && <form key={resetFor.id} className="account-form office-record" onSubmit={event => void save(event, resetFor)}>
        <h3>Reset password for {resetFor.name}</h3>
        <label>New password<input name="password" type="password" minLength={12} maxLength={128} required autoComplete="new-password" /></label>
        <label>Confirm password<input name="confirm" type="password" minLength={12} maxLength={128} required autoComplete="new-password" /></label>
        <button className="button primary" disabled={busy}>Reset password</button>
        <button className="button secondary" type="button" disabled={busy} onClick={() => setResetFor(null)}>Cancel</button>
      </form>}
    </section>
  </>;
}
