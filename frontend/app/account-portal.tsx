"use client";

import Link from "next/link";
import { useEffect, useId, useState } from "react";
import type { FormEvent } from "react";
import SignupPhoto, { encodePhoto } from "./signup-photo";
import UserDashboard from "./user-dashboard";
import FacilityInbox from "./facilities/inbox";
import OfficeDashboard, { type OfficePage } from "./office-dashboard";

type Portal = "public" | "operator" | "admin" | "facility";
type Account = { name: string; email: string; role: Portal };

const accountFieldLabels: Record<string, string> = {
  name: "Full name",
  email: "Email",
  password: "Password",
  birthplace: "Place of birth",
  date_of_birth: "Date of birth",
  phone: "Phone number",
  emergency_contact_name: "Contact’s full name",
  emergency_contact_phone: "Contact’s phone number",
  emergency_contact_relation: "Relationship to you",
  blood_group: "Blood group",
  medical_history: "Medical history",
  disability: "Disability or accessibility needs",
  photo_base64: "Profile photo",
};

export function validationMessage(detail: unknown): string {
  if (typeof detail === "string" && detail) return detail;
  const messages = Array.isArray(detail) ? detail.flatMap((issue: unknown) => {
    if (!issue || typeof issue !== "object" || !("msg" in issue) || typeof issue.msg !== "string") return [];
    const field = "loc" in issue && Array.isArray(issue.loc) ? issue.loc.at(-1) : undefined;
    const label = typeof field === "string" ? accountFieldLabels[field] : undefined;
    return [label ? `${label}: ${issue.msg}` : issue.msg];
  }) : [];
  return messages.join("\n") || "Check your entries and try again.";
}

async function accountRequest(path: string, payload?: object) {
  return fetch(`/api/account/${path}`, {
    cache: "no-store",
    headers: {
      ...(window.location.pathname.startsWith("/office") || window.location.pathname.startsWith("/operations")
        ? {"X-Rapid-Portal": "staff"} : {}),
      ...(payload ? {"Content-Type": "application/json"} : {}),
    },
    ...(payload && {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  });
}

export default function AccountPortal({ portal, officePage = "overview" }: { portal: Portal; officePage?: OfficePage }) {
  const staff = portal !== "public";
  const operator = portal === "operator";
  const [account, setAccount] = useState<Account | null>(null);
  const [signup, setSignup] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [notice, setNotice] = useState("");
  const [promptLocation, setPromptLocation] = useState(false);

  useEffect(() => {
    let active = true;
    function readMode() {
      setSignup(!staff && window.location.hash === "#signup");
      setPhoto(null);
      setMessage("");
      setNotice("");
    }

    readMode();
    window.addEventListener("hashchange", readMode);
    accountRequest(portal === "facility" ? "me?portal=facility" : "me")
      .then(async (response) => {
        if (!response.ok && response.status !== 401) throw new Error("Account service unavailable");
        if (!response.ok) return;
        const existing: Account = await response.json();
        if (!active || existing.role !== portal) return;
        if ((existing.role === "admin" || existing.role === "operator") && !sessionStorage.getItem("rapid-office-session")) {
          await accountRequest("logout", {});
          return;
        }
        setAccount(existing);
        if ((existing.role === "admin" || existing.role === "operator") && navigator.userAgent.includes("RapidAidAndroid/2")) {
          window.location.assign("rapidaid://office/start");
        }

      })
      .catch(() => {
        if (active) setMessage("We couldn’t check your sign-in. Please try signing in again.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      window.removeEventListener("hashchange", readMode);
    };
  }, [staff, portal]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (signup && !photo) {
      setMessage("Take or choose a profile photo before creating your account.");
      return;
    }
    setBusy(true);
    setMessage("");
    setNotice("");

    const values = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const path = signup ? "register" : "login";
      const payload = signup && photo
        ? {
            ...values,
            photo_base64: await encodePhoto(photo),
            blood_group: values.blood_group || null,
            medical_history: values.medical_history || null,
            disability: values.disability || null,
          }
        : { ...values, portal };
      const response = await accountRequest(path, payload);
      if (!response.ok) {
        if (response.status === 401) setMessage("The email or password is incorrect.");
        else if (response.status === 409) setMessage("An account already uses this email. Try signing in.");
        else if (response.status === 422) {
          const { detail } = await response.json();
          setMessage(validationMessage(detail));
        }
        else setMessage("We couldn’t complete your request. Please try again.");
        return;
      }
      if (signup) {
        window.history.replaceState(null, "", window.location.pathname);
        setSignup(false);
        setPhoto(null);
        setNotice("Your account is ready. Sign in to continue.");
      } else {
        const signedIn: Account = await response.json();
        if (signedIn.role === "admin" || signedIn.role === "operator") {
          sessionStorage.setItem("rapid-office-session", "active");
          if (navigator.userAgent.includes("RapidAidAndroid/2")) window.location.assign("rapidaid://office/start");
        }
        setAccount(signedIn);
        setPromptLocation(!staff);
      }
    } catch {
      setMessage("We couldn’t complete your request. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setMessage("");
    try {
      const response = await accountRequest(portal === "facility" ? "logout?portal=facility" : "logout", {});
      if (!response.ok) throw new Error("Sign-out failed");
      sessionStorage.removeItem("rapid-office-session");
      if ((portal === "admin" || portal === "operator") && navigator.userAgent.includes("RapidAidAndroid/2")) {
        window.location.assign("rapidaid://office/stop");
      }
      setAccount(null);
      setPromptLocation(false);
    } catch {
      setMessage("We couldn’t sign you out. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return <main className="frame portal"><p role="status">Opening {portal === "facility" ? "the facility portal" : operator ? "Operations" : staff ? "Office" : "your account"}…</p></main>;
  }

  if (account?.role === "public") {
    return <UserDashboard account={account} promptLocation={promptLocation} busy={busy} message={message} onSignOut={signOut} />;
  }

  if (account?.role === "facility") return <FacilityInbox busy={busy} onSignOut={signOut} message={message} />;

  if (account) {
    return <OfficeDashboard page={operator && officePage === "overview" ? "reports" : officePage} operator={operator} account={account} busy={busy} message={message} onSignOut={signOut} />;
  }

  const heading = portal === "facility" ? "Facility sign in" : operator ? "Operator sign-in" : staff ? "Office sign-in" : signup ? "Create your account" : "Sign in";

  return (
    <main className="frame portal">
      <div className="portal-heading">
        <h1>{heading}</h1>
        {signup && <p>Use fictional details for your simulation profile.</p>}
      </div>
      <form className="panel account-form" key={signup ? "signup" : "signin"} onSubmit={submit}>
        {notice && <p className="form-notice" role="status">{notice}</p>}
        {message && <p className="form-error" role="alert">{message}</p>}
        {signup ? (
          <>
            <SignupFields />
            <SignupPhoto photo={photo} onChange={setPhoto} />
          </>
        ) : <CredentialsFields signup={false} />}
        <button type="submit" className="button primary" disabled={busy}>
          {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}
        </button>
      </form>
      {portal === "facility" ? <p className="switch-mode"><Link href="/facilities/register">Register a facility</Link></p> : staff ? (
        <nav className="switch-mode actions" aria-label="Staff sign-in navigation">
          <Link href="/">← Back to home</Link>
          <Link href={operator ? "/office" : "/operations"}>{operator ? "Office sign-in" : "Operator sign-in"}</Link>
        </nav>
      ) : (
        <p className="switch-mode">
          {signup ? "Already have an account? " : "New to Rapid AID? "}
          <a href={signup ? "/account" : "#signup"}>{signup ? "Sign in" : "Create an account"}</a>
        </p>
      )}
    </main>
  );
}

export function CredentialsFields({ signup }: { signup: boolean }) {
  const [showPassword, setShowPassword] = useState(false);
  const passwordId = useId();
  const passwordHintId = `${passwordId}-hint`;

  return (
    <>
      <label>Email<input name="email" type="email" autoComplete="email" maxLength={254} required /></label>
      <div className="password-field">
        <label htmlFor={passwordId}>Password</label>
        <div className="password-control">
          <input
            id={passwordId}
            name="password"
            type={showPassword ? "text" : "password"}
            autoComplete={signup ? "new-password" : "current-password"}
            autoCapitalize="none"
            spellCheck={false}
            minLength={signup ? 12 : undefined}
            maxLength={128}
            aria-describedby={signup ? passwordHintId : undefined}
            required
          />
          <button
            className="password-toggle"
            type="button"
            aria-label={showPassword ? "Hide password" : "Show password"}
            aria-controls={passwordId}
            onClick={() => setShowPassword((visible) => !visible)}
          >
            <span className="password-eye" aria-hidden="true" />
            {showPassword && <span className="password-eye-slash" aria-hidden="true" />}
          </button>
        </div>
        {signup && <small id={passwordHintId}>Use at least 12 characters.</small>}
      </div>
    </>
  );
}

function SignupFields() {
  return (
    <>
      <fieldset>
        <legend>Personal details</legend>
        <label>Full name<input name="name" autoComplete="name" maxLength={120} required /></label>
        <label>Date of birth<input name="date_of_birth" type="date" autoComplete="bday" max={new Date().toISOString().slice(0, 10)} required /></label>
        <label>Place of birth<input name="birthplace" maxLength={120} required /></label>
        <CredentialsFields signup />
        <label>Phone number<input name="phone" type="tel" autoComplete="tel" minLength={7} maxLength={35} required /></label>
      </fieldset>
      <fieldset>
        <legend>Emergency contact</legend>
        <label>Contact’s full name<input name="emergency_contact_name" autoComplete="section-emergency name" maxLength={120} required /></label>
        <label>Contact’s phone number<input name="emergency_contact_phone" type="tel" autoComplete="section-emergency tel" minLength={7} maxLength={35} required /></label>
        <label>Relationship to you<input name="emergency_contact_relation" placeholder="e.g. Parent" maxLength={80} required /></label>
      </fieldset>
      <fieldset>
        <legend>Health and accessibility <span>(optional)</span></legend>
        <label>
          Blood group
          <select name="blood_group" defaultValue="">
            <option value="">Select if known</option>
            {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((group) => <option key={group}>{group}</option>)}
          </select>
        </label>
        <label>Medical conditions or illness history<textarea name="medical_history" rows={3} maxLength={1500} /></label>
        <label>Disability or accessibility needs<textarea name="disability" rows={3} maxLength={1500} /></label>
      </fieldset>
    </>
  );
}
