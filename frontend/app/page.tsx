import Link from "next/link";

const portals = [
  { name: "User", href: "/account", icon: "M20 21v-2a5 5 0 0 0-5-5H9a5 5 0 0 0-5 5v2 M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0" },
  { name: "Admin", href: "/office", icon: "M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6Z M8 12l3 3 5-6" },
  { name: "Operator", href: "/operations", icon: "M3 14v-3a9 9 0 0 1 18 0v6a4 4 0 0 1-4 4h-4 M3 11h4v6H3z M21 11h-4v6h4" },
  { name: "Facility", href: "/facilities", icon: "M5 21V3h14v18 M3 21h18 M12 6v6 M9 9h6 M10 21v-5h4v5" },
];

export default function Home() {
  return (
    <main className="frame welcome">
      <section className="welcome-content" aria-labelledby="welcome-title">
        <p className="simulation-label">Emergency response simulation</p>
        <h1 id="welcome-title">Be ready to<br />ask for help.</h1>
        <p className="intro-copy">Set up your profile and emergency contact before you need to report an incident.</p>
        <div className="actions">
          <Link href="/account#signup" className="button primary">Create an account</Link>
          <Link href="/account" className="button secondary">Sign in</Link>
        </div>
        <nav className="welcome-portals" aria-labelledby="portal-label">
          <h2 id="portal-label">Choose your portal</h2>
          {portals.map(({ name, href, icon }) => (
            <Link key={href} href={href} className="button secondary">
              <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <path d={icon} />
              </svg>
              {name}
            </Link>
          ))}
        </nav>
        <p className="simulation-note">Use fictional information in this academic simulation.</p>
      </section>
      <div className="welcome-visual" aria-hidden="true">
        <div className="signal-ring signal-ring-outer" />
        <div className="signal-ring signal-ring-inner" />
        <div className="signal-mark">+</div>
      </div>
    </main>
  );
}
