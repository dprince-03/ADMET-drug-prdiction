/**
 * What this is, what it is for, and what it must not be used for.
 *
 * Carries the scope limits from 15-SCOPE-AND-LIMITS plainly: this predicts ADMET properties for
 * research triage. It is not a clinical tool, it does not replace an assay, and a prediction
 * outside the applicability domain is a guess the interface labels as one.
 *
 * Scaffold: renders a placeholder rather than throwing. A page that throws fails `next build`,
 * because Next prerenders routes at build time — so an unimplemented page must still render.
 */

export const metadata = {
  title: "About — ADMET",
};

export default function AboutPage() {
  return (
    <main>
      <h1>About</h1>
      <p className="muted">Not implemented yet.</p>
    </main>
  );
}
