import "./globals.css";
import Link from "next/link";

export const metadata = {
  title: "ADMET-DL",
  description:
    "Research-use ADMET prediction and synthetic feasibility from molecular structure. Not clinical guidance.",
};

/**
 * Root layout.
 *
 * The footer disclaimer is not decoration. 12-RISKS R-10 and 15-SCOPE-AND-LIMITS §8: a page that
 * outputs toxicity numbers invites misreading, and the disclaimer is the cheapest correction
 * available. It is rendered on every route, not only where predictions appear.
 *
 * @param {{ children: React.ReactNode }} props
 */
export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <header
          style={{
            borderBottom: "1px solid var(--border)",
            background: "var(--surface)",
          }}
        >
          <nav
            className="container"
            style={{
              padding: "0.9rem 1.25rem",
              display: "flex",
              alignItems: "baseline",
              gap: "1.5rem",
            }}
          >
            <Link href="/" style={{ fontWeight: 650, textDecoration: "none", color: "var(--text)" }}>
              ADMET&#8209;DL
            </Link>
            <Link href="/" className="small">
              Single molecule
            </Link>
            <Link href="/batch" className="small">
              Batch
            </Link>
            <span className="small muted" style={{ marginLeft: "auto" }}>
              Research use only
            </span>
          </nav>
        </header>

        <main>{children}</main>

        <footer
          className="container small muted"
          style={{ paddingTop: "2rem", borderTop: "1px solid var(--border)", marginTop: "3rem" }}
        >
          <p style={{ margin: 0 }}>
            Predictions are for research triage only and are never guidance about patients. No
            experimental or clinical validation has been performed. Reliability varies sharply by
            endpoint — each prediction carries its own test metric and applicability flag.
          </p>
        </footer>
      </body>
    </html>
  );
}
